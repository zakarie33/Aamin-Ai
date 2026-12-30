import json
import sqlite3
import os
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path

from . import memory

OPEN_STATUSES = {"review", "escalated"}
ROOT = Path(__file__).resolve().parents[1]
# Railway announces an attached volume in RAILWAY_VOLUME_MOUNT_PATH; anything outside it is lost on redeploy.
DB = Path(os.environ.get("AAMIN_DB_PATH") or Path(os.environ.get("RAILWAY_VOLUME_MOUNT_PATH") or ROOT / "data") / "aamin.sqlite3")
_workspace = ContextVar("aamin_workspace", default=None)

def db_path():
    """The database of the current request: a visitor's workspace in the public demo, otherwise the main one."""
    return _workspace.get() or DB

@contextmanager
def workspace(path):
    """Use another database inside this block. None selects the main one."""
    token = _workspace.set(path)
    try:
        yield
    finally:
        _workspace.reset(token)

_read_only = ContextVar("aamin_read_only", default=False)

@contextmanager
def read_only():
    """Inside this block SQLite itself refuses every write, whatever the calling code does."""
    token = _read_only.set(True)
    try:
        yield
    finally:
        _read_only.reset(token)

def now():
    return datetime.now(timezone.utc).isoformat()

@contextmanager
def connect():
    """One transaction. sqlite3's own context manager commits but never closes the file."""
    if _read_only.get():
        conn = sqlite3.connect(db_path().resolve().as_uri() + "?mode=ro", timeout=10, uri=True)
    else:
        path = db_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, timeout=10)
    try:
        conn.row_factory = sqlite3.Row
        with conn:
            yield conn
    finally:
        conn.close()

def init():
    with connect() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS cases (
          id TEXT PRIMARY KEY, created_at TEXT NOT NULL, context TEXT NOT NULL,
          analysis TEXT NOT NULL, status TEXT NOT NULL, decision TEXT, updated_at TEXT NOT NULL
        )""")
        # Operational metadata only: never message text, prompts, responses or credentials.
        c.execute("""CREATE TABLE IF NOT EXISTS llm_usage (
          id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, case_id TEXT NOT NULL,
          model TEXT NOT NULL, outcome TEXT NOT NULL, failure_code TEXT, requests INTEGER NOT NULL,
          retries INTEGER NOT NULL, prompt_tokens INTEGER, completion_tokens INTEGER, cost REAL,
          latency_ms INTEGER NOT NULL
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS decisions (
          id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT NOT NULL, at TEXT NOT NULL, actor TEXT NOT NULL,
          action TEXT NOT NULL, note TEXT NOT NULL, from_status TEXT NOT NULL, to_status TEXT NOT NULL
        )""")
        c.execute("CREATE INDEX IF NOT EXISTS decisions_case ON decisions (case_id)")
        # History is append-only; only an explicit demo reset removes it.
        c.execute("""CREATE TRIGGER IF NOT EXISTS decisions_no_update BEFORE UPDATE ON decisions
          BEGIN SELECT RAISE(ABORT, 'Decision history cannot be changed'); END""")
        c.execute("""CREATE TABLE IF NOT EXISTS activity (
          id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT NOT NULL, at TEXT NOT NULL, kind TEXT NOT NULL, data TEXT NOT NULL
        )""")
        c.execute("CREATE INDEX IF NOT EXISTS activity_case ON activity (case_id)")
        c.execute("""CREATE TABLE IF NOT EXISTS red_files (
          id TEXT PRIMARY KEY, sender TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL, status TEXT NOT NULL,
          reported_count INTEGER NOT NULL
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS red_file_decisions (
          id INTEGER PRIMARY KEY AUTOINCREMENT, red_file_id TEXT NOT NULL, at TEXT NOT NULL, actor TEXT NOT NULL,
          action TEXT NOT NULL, note TEXT NOT NULL, from_status TEXT NOT NULL, to_status TEXT NOT NULL
        )""")
        # Simulated outbox. Nothing reads it to contact a real provider.
        c.execute("""CREATE TABLE IF NOT EXISTS provider_escalations (
          id INTEGER PRIMARY KEY AUTOINCREMENT, red_file_id TEXT NOT NULL, at TEXT NOT NULL, kind TEXT NOT NULL,
          summary TEXT NOT NULL, report TEXT NOT NULL
        )""")
        for table in ("red_file_decisions", "provider_escalations"):
            c.execute(f"""CREATE TRIGGER IF NOT EXISTS {table}_no_update BEFORE UPDATE ON {table}
              BEGIN SELECT RAISE(ABORT, 'Red File history cannot be changed'); END""")
        # Carry over decisions saved before the history table existed.
        for row in c.execute("""SELECT id, status, decision FROM cases WHERE decision IS NOT NULL
                                AND id NOT IN (SELECT case_id FROM decisions)""").fetchall():
            _record_decision(c, row["id"], json.loads(row["decision"]), "review", row["status"])

def _record_decision(c, case_id, decision, before, after):
    c.execute("INSERT INTO decisions (case_id, at, actor, action, note, from_status, to_status) VALUES (?, ?, ?, ?, ?, ?, ?)",
              (case_id, decision["at"], decision["actor"], decision["action"], decision["note"], before, after))

def _with_history(c, cases):
    history = {}
    for row in c.execute("SELECT * FROM decisions ORDER BY id"):
        item = dict(row)
        history.setdefault(item.pop("case_id"), []).append(item)
    return [{**case, "history": history.get(case["id"], [])} for case in cases]

def decode(row):
    if not row:
        return None
    obj = dict(row)
    for key in ("context", "analysis", "decision"):
        if obj.get(key):
            obj[key] = json.loads(obj[key])
    return obj

def save(case_id, context, analysis):
    timestamp = now()
    status = "review" if analysis["risk"] != "low" else "cleared"
    with connect() as c:
        c.execute("INSERT INTO cases VALUES (?, ?, ?, ?, ?, ?, ?)",
                  (case_id, timestamp, json.dumps(context, ensure_ascii=False),
                   json.dumps(analysis, ensure_ascii=False), status, None, timestamp))
    if analysis.get("usage"):
        log_usage(case_id, analysis["usage"])
    return get(case_id)

def _log_usage(c, case_id, usage, timestamp):
    c.execute("""INSERT INTO llm_usage (created_at, case_id, model, outcome, failure_code, requests, retries,
                         prompt_tokens, completion_tokens, cost, latency_ms)
                         VALUES (:created_at, :case_id, :model, :outcome, :failure_code, :requests, :retries,
                         :prompt_tokens, :completion_tokens, :cost, :latency_ms)""",
                      {**usage, "created_at": timestamp, "case_id": case_id})

def log_usage(label, usage):
    """Always in the main database, so the total and the daily limit cover every workspace."""
    with workspace(None), connect() as c:
        _log_usage(c, label, usage, now())

def usage_since(day):
    with workspace(None), connect() as c:
        return c.execute("SELECT COUNT(*) FROM llm_usage WHERE created_at >= ?", (day,)).fetchone()[0]

def case_count():
    with connect() as c:
        return c.execute("SELECT COUNT(*) FROM cases").fetchone()[0]

def usage_report(limit=50):
    with workspace(None), connect() as c:
        totals = dict(c.execute("""SELECT COUNT(*) AS runs, COALESCE(SUM(outcome='completed'), 0) AS completed,
            COALESCE(SUM(outcome='failed'), 0) AS failed, COALESCE(SUM(requests), 0) AS requests,
            COALESCE(SUM(retries), 0) AS retries, SUM(prompt_tokens) AS prompt_tokens,
            SUM(completion_tokens) AS completion_tokens, SUM(cost) AS cost FROM llm_usage""").fetchone())
        recent = [dict(r) for r in c.execute("SELECT * FROM llm_usage ORDER BY id DESC LIMIT ?", (limit,))]
    return {"totals": totals, "recent": recent}

def get(case_id):
    with connect() as c:
        case = decode(c.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone())
        return _with_history(c, [case])[0] if case else None

def all_cases():
    with connect() as c:
        return _with_history(c, [decode(row) for row in c.execute("SELECT * FROM cases ORDER BY created_at DESC")])

def recent_records(limit=500):
    """Earlier cases for cross-case memory, newest first."""
    with connect() as c:
        return [memory.record(decode(row)) for row in c.execute("SELECT * FROM cases ORDER BY created_at DESC LIMIT ?", (limit,))]

def add_activity(case_id, kind, data):
    with connect() as c:
        c.execute("INSERT INTO activity (case_id, at, kind, data) VALUES (?, ?, ?, ?)",
                  (case_id, now(), kind, json.dumps(data, ensure_ascii=False)))

def activity(after=0, case_id=None, limit=300):
    """Rows newer than `after`, oldest first. Without a cursor, the most recent rows."""
    where, values = ("id > ? AND case_id = ?", [after, case_id]) if case_id else ("id > ?", [after])
    order = "ASC" if after or case_id else "DESC"
    with connect() as c:
        rows = [dict(r) for r in c.execute(f"SELECT * FROM activity WHERE {where} ORDER BY id {order} LIMIT ?", [*values, limit])]
    for row in rows:
        row["data"] = json.loads(row["data"])
    return sorted(rows, key=lambda r: r["id"])

def decide(case_id, action, note):
    with connect() as c:
        case = decode(c.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone())
        if not case:
            raise KeyError("Case not found")
        before = case["status"]
        if before not in OPEN_STATUSES:
            raise ValueError("This case is not pending review")
        if before == "escalated" and action == "escalate":
            raise ValueError("This case is already escalated")
        if action == "simulate_hold" and not case["context"]["has_pending"]:
            raise ValueError("No pending simulated transfer exists")
        status = {"simulate_hold": "held", "escalate": "escalated", "dismiss": "dismissed"}[action]
        decision = {"action": action, "note": note, "at": now(), "simulation_only": True,
                    "actor": "Demo analyst"}
        if action == "simulate_hold":
            for event in case["context"]["events"]:
                if event["type"] == "TRANSFER" and event["status"] == "pending":
                    event["status"] = "held (simulated)"
        result = c.execute("""UPDATE cases SET status=?, decision=?, context=?, updated_at=?
                     WHERE id=? AND status=?""", (status, json.dumps(decision),
                     json.dumps(case["context"], ensure_ascii=False), now(), case_id, before))
        if result.rowcount != 1:
            raise ValueError("Case already reviewed")
        _record_decision(c, case_id, decision, before, status)
    return get(case_id)

def reset():
    with connect() as c:
        for table in ("cases", "decisions", "activity", "red_files", "red_file_decisions", "provider_escalations"):
            c.execute(f"DELETE FROM {table}")
