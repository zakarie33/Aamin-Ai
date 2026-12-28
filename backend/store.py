import json
import sqlite3
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = Path(os.environ.get("AAMIN_DB_PATH", str(ROOT / "data" / "aamin.sqlite3")))

def now():
    return datetime.now(timezone.utc).isoformat()

@contextmanager
def connect():
    """One transaction. sqlite3's own context manager commits but never closes the file."""
    DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB, timeout=10)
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
        usage = analysis.get("usage")
        if usage:
            c.execute("""INSERT INTO llm_usage (created_at, case_id, model, outcome, failure_code, requests, retries,
                         prompt_tokens, completion_tokens, cost, latency_ms)
                         VALUES (:created_at, :case_id, :model, :outcome, :failure_code, :requests, :retries,
                         :prompt_tokens, :completion_tokens, :cost, :latency_ms)""",
                      {**usage, "created_at": timestamp, "case_id": case_id})
    return get(case_id)

def usage_report(limit=50):
    with connect() as c:
        totals = dict(c.execute("""SELECT COUNT(*) AS runs, COALESCE(SUM(outcome='completed'), 0) AS completed,
            COALESCE(SUM(outcome='failed'), 0) AS failed, COALESCE(SUM(requests), 0) AS requests,
            COALESCE(SUM(retries), 0) AS retries, SUM(prompt_tokens) AS prompt_tokens,
            SUM(completion_tokens) AS completion_tokens, SUM(cost) AS cost FROM llm_usage""").fetchone())
        recent = [dict(r) for r in c.execute("SELECT * FROM llm_usage ORDER BY id DESC LIMIT ?", (limit,))]
    return {"totals": totals, "recent": recent}

def get(case_id):
    with connect() as c:
        return decode(c.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone())

def all_cases():
    with connect() as c:
        return [decode(row) for row in c.execute("SELECT * FROM cases ORDER BY created_at DESC")]

def decide(case_id, action, note):
    with connect() as c:
        case = decode(c.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone())
        if not case:
            raise KeyError("Case not found")
        if case["status"] != "review":
            raise ValueError("This case is not pending review")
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
                     WHERE id=? AND status='review'""", (status, json.dumps(decision),
                     json.dumps(case["context"], ensure_ascii=False), now(), case_id))
        if result.rowcount != 1:
            raise ValueError("Case already reviewed")
    return get(case_id)

def reset():
    with connect() as c:
        c.execute("DELETE FROM cases")
