"""Sender reputation and Red Files, computed from every saved case of a sender.

Counts are always recalculated from the cases, so dismissing one takes effect at once. Provider
escalations are written to a local simulated outbox; nothing is sent anywhere. Creating a Red File and
escalating it are automatic. Blocking a sender is not: it needs an explicit analyst decision.
"""
import json
import logging
import os
from threading import Lock
from uuid import uuid4

from . import store
from .memory import MIN_WORDS, SIMILARITY, record

log = logging.getLogger("uvicorn.error")
DEFAULT_THRESHOLD = 4  # the first incident and three more
_lock = Lock()
UNIDENTIFIED = "UNKNOWN-"  # messages typed or uploaded by the user, whose real sender is not known

PATTERNS = {"credential_request": "PIN or code theft", "phishing_link": "Phishing link", "advance_fee": "Prize or advance fee",
            "impersonation": "Impersonation", "account_threat": "Account threat", "payer_mismatch": "Refund to the wrong person",
            "fake_refund": "Fake refund"}
# These come from earlier cases. Counting them as evidence would let an accusation confirm itself.
HISTORY_SIGNALS = {"repeat_sender", "recurring_pattern", "repeat_target"}
ACTIONS = {"block_sender": "blocked", "monitor": "monitoring", "close": "closed", "lift_block": "open"}
ALLOWED = {"open": {"block_sender", "monitor", "close"}, "monitoring": {"block_sender", "close"},
           "blocked": {"lift_block"}, "closed": set()}


def threshold():
    raw = os.getenv("AAMIN_RED_FILE_THRESHOLD", "").strip()
    if not raw:
        return DEFAULT_THRESHOLD
    try:
        value = int(raw)
    except ValueError:
        value = 0
    if not 2 <= value <= 100:
        log.warning("AAMIN_RED_FILE_THRESHOLD must be a whole number from 2 to 100; using %s", DEFAULT_THRESHOLD)
        return DEFAULT_THRESHOLD
    return value


def assess(case):
    """Fraud patterns this case supports with its own evidence, and why it does not count if it does not."""
    analysis = case["analysis"]
    if analysis["risk"] != "high":
        return [], "Not high risk"
    if not analysis.get("verdicts"):
        return [], "Saved before evidence was recorded"
    signals = {s["code"]: s["severity"] for s in analysis["verdicts"]["rules"]["signals"] if s["code"] not in HISTORY_SIGNALS}
    credit = next((t["result"] for t in analysis["trace"] if t["tool"] == "verify_credit"), {})
    patterns = [code for code in PATTERNS if signals.get(code) == "high"]
    if "refund_request" in signals and credit.get("match") is False:
        patterns.append("fake_refund")
    if not patterns:  # the model or case history raised the risk; accept it only if this message also gave cause for concern
        patterns = [code for code in PATTERNS if signals.get(code) == "medium"]
    return patterns, None if patterns else "High risk without independent evidence in this case"


def _same_event(a, b):
    """The same message to the same customer, allowing for small edits and different amounts."""
    if a["customer"] != b["customer"]:
        return False
    x, y = a["words"], b["words"]
    return a["sms"] == b["sms"] or (min(len(x), len(y)) >= MIN_WORDS and len(x & y) / len(x | y) >= SIMILARITY)


def _actions(patterns, spoofing):
    if spoofing:
        return ["Do not block this name. It belongs to a verified sender and may be spoofed.",
                "Trace messages that carry this name but did not come through its registered route.",
                "Tell the real owner of the name and warn the affected customers."]
    steps = ["Confirm where the messages really came from. A sender ID can be spoofed."]
    if {"fake_refund", "payer_mismatch"} & patterns:
        steps.append("Review pending transfers linked to these cases before they complete.")
    if "credential_request" in patterns:
        steps.append("Help the affected customers change their PIN through an official channel.")
    if "phishing_link" in patterns:
        steps.append("Check the links in these messages and ask for them to be taken down.")
    if {"impersonation", "account_threat", "advance_fee"} & patterns:
        steps.append("Warn customers that the provider never asks for fees by SMS.")
    return steps + ["Block the sender only if a person approves it after the origin check."]


def _build(sender, cases):
    """`cases` is every saved case of one sender, oldest first."""
    events, excluded = [], []
    for case in cases:
        patterns, reason = assess(case)
        if reason:
            if case["analysis"]["risk"] == "high":
                excluded.append({"case_id": case["id"], "reason": reason})
            continue
        row = record(case)
        group = next((g for g in events if any(_same_event(row, r) for r, _, _ in g)), None)
        if group is None:
            events.append([(row, case, patterns)])
        else:
            group.append((row, case, patterns))
    incidents = []
    for group in events:
        held = next((g for g in group if g[1]["status"] == "held"), None)
        if held is None and any(g[1]["status"] == "dismissed" for g in group):
            # An analyst judged this event, so a replay of it does not count either.
            excluded += [{"case_id": c["id"], "reason": "Dismissed by an analyst" if c["status"] == "dismissed" else "Repeat of a dismissed event"}
                         for _, c, _ in group]
            continue
        _, case, patterns = held or group[0]
        incidents.append({
            "case_id": case["id"], "title": case["context"]["title"], "at": group[0][1]["created_at"], "customer": case["context"]["customer"],
            "status": case["status"], "message": case["context"]["sms"], "patterns": [PATTERNS[p] for p in patterns], "codes": patterns,
            "evidence": [{"label": e["label"], "detail": e["detail"]} for e in case["analysis"]["evidence"]
                         if e["tone"] in {"warn", "bad"} and e["label"] != "Case history"],
            "repeats": [c["id"] for _, c, _ in group if c["id"] != case["id"]]})
        excluded += [{"case_id": c["id"], "reason": "Repeat of " + case["id"]} for _, c, _ in group if c["id"] != case["id"]]
    counts = {}
    for incident in incidents:
        for name in incident["patterns"]:
            counts[name] = counts.get(name, 0) + 1
    limit, spoofing = threshold(), any(c["context"]["verified_sender"] for c in cases)
    return {"sender": sender, "spoofing": spoofing, "incident_count": len(incidents), "threshold": limit,
            "reached": len(incidents) >= limit, "customers": len({i["customer"] for i in incidents}),
            "patterns": [{"name": n, "count": k} for n, k in sorted(counts.items(), key=lambda x: (-x[1], x[0]))],
            "incidents": incidents[::-1], "excluded": excluded,
            "first_seen": incidents[0]["at"] if incidents else None, "last_seen": max((i["at"] for i in incidents), default=None),
            "recommended_actions": _actions({p for i in incidents for p in i["codes"]}, spoofing)}


def _key(sender):
    return " ".join(sender.split()).upper()


def _profiles(c, sender=None):
    # Verified senders with no fraud case stay out of the list, but their verified cases must be read to spot spoofing.
    where, values = ("WHERE UPPER(TRIM(json_extract(context, '$.sender'))) = ?", [_key(sender)]) if sender else ("", [])
    groups = {}
    for row in c.execute(f"SELECT * FROM cases {where} ORDER BY created_at, rowid", values):
        case = store.decode(row)
        groups.setdefault(_key(case["context"]["sender"]), []).append(case)
    return {key: _build(key, cases) for key, cases in groups.items()}


def _escalate(c, file_id, kind, profile, summary):
    # Data minimisation: the provider report carries case IDs, never message text or customer IDs.
    report = {"sender": profile["sender"], "type": "possible_spoofing" if profile["spoofing"] else "suspicious_sender",
              "incident_count": profile["incident_count"], "patterns": profile["patterns"], "first_seen": profile["first_seen"],
              "last_seen": profile["last_seen"], "case_ids": [i["case_id"] for i in profile["incidents"]],
              "recommended_actions": profile["recommended_actions"]}
    c.execute("INSERT INTO provider_escalations (red_file_id, at, kind, summary, report) VALUES (?, ?, ?, ?, ?)",
              (file_id, store.now(), kind, summary, json.dumps(report, ensure_ascii=False)))


def sync(sender):
    """Bring one sender's Red File in line with its cases. Safe to repeat: no change means no new record."""
    if _key(sender).startswith(UNIDENTIFIED):
        return None, None
    with _lock, store.connect() as c:
        profile = _profiles(c, sender).get(_key(sender))
        if profile is None:
            return None, None
        count, row = profile["incident_count"], c.execute("SELECT * FROM red_files WHERE sender = ?", (profile["sender"],)).fetchone()
        change = None
        if row is None:
            if profile["reached"]:
                file_id = "RF-" + uuid4().hex[:8].upper()
                c.execute("INSERT INTO red_files (id, sender, created_at, status, reported_count) VALUES (?, ?, ?, 'open', ?)",
                          (file_id, profile["sender"], store.now(), count))
                _escalate(c, file_id, "created", profile, f"{count} separate incidents reached the limit of {profile['threshold']}.")
                change = "created"
        elif count != row["reported_count"]:
            c.execute("UPDATE red_files SET reported_count = ? WHERE id = ?", (count, row["id"]))
            if count < row["reported_count"]:
                change = "correction"
                _escalate(c, row["id"], change, profile, f"Count corrected from {row['reported_count']} to {count} after a review.")
            elif profile["reached"]:
                change = "update"
                _escalate(c, row["id"], change, profile, f"New activity: {count} separate incidents.")
                if row["status"] == "closed":  # closed files return to a person, never straight to a restriction
                    c.execute("UPDATE red_files SET status = 'open' WHERE id = ?", (row["id"],))
        return _with_file(c, profile), change


def _with_file(c, profile):
    row = c.execute("SELECT * FROM red_files WHERE sender = ?", (profile["sender"],)).fetchone()
    if row is None:
        return {**profile, "red_file": None}
    history = [dict(r) for r in c.execute("SELECT id, at, actor, action, note, from_status, to_status FROM red_file_decisions WHERE red_file_id = ? ORDER BY id", (row["id"],))]
    sent = [{**dict(r), "report": json.loads(r["report"])} for r in
            c.execute("SELECT id, at, kind, summary, report FROM provider_escalations WHERE red_file_id = ? ORDER BY id", (row["id"],))]
    allowed = set(ALLOWED[row["status"]])
    if profile["spoofing"] or not profile["reached"]:
        allowed.discard("block_sender")
    return {**profile, "red_file": {"id": row["id"], "created_at": row["created_at"], "status": row["status"], "history": history,
                                    "escalations": sent, "allowed_actions": sorted(allowed), "delivery": "simulated"}}


def sync_all():
    """Used at startup, so saved cases and a changed threshold are taken into account."""
    with store.connect() as c:
        senders = [r[0] for r in c.execute("SELECT DISTINCT json_extract(context, '$.sender') FROM cases")]
    for sender in senders:
        sync(sender)


def report():
    with store.connect() as c:
        rows = [_with_file(c, p) for p in _profiles(c).values()]
    rows = [p for p in rows if (p["incident_count"] or p["red_file"]) and not p["sender"].startswith(UNIDENTIFIED)]
    rows.sort(key=lambda p: (p["red_file"] is not None, p["incident_count"], p["last_seen"] or ""), reverse=True)
    return {"threshold": threshold(), "senders": rows}


def decide(file_id, action, note, spoofing_considered=False):
    """An analyst's decision. Simulation only: no network, sender or transaction is touched."""
    with _lock, store.connect() as c:
        row = c.execute("SELECT * FROM red_files WHERE id = ?", (file_id,)).fetchone()
        if row is None:
            raise KeyError("Red File not found")
        profile = _with_file(c, _profiles(c, row["sender"])[row["sender"]])
        if action == "block_sender" and "block_sender" in ALLOWED[row["status"]]:
            if profile["spoofing"]:
                raise ValueError("This name belongs to a verified sender and may be spoofed, so it cannot be blocked")
            if not profile["reached"]:
                raise ValueError("This sender no longer has enough confirmed incidents to be blocked")
            if not spoofing_considered:
                raise ValueError("Confirm that you considered sender spoofing before blocking")
        if action not in profile["red_file"]["allowed_actions"]:
            raise ValueError("This action is not available for the Red File's current status")
        c.execute("UPDATE red_files SET status = ? WHERE id = ?", (ACTIONS[action], file_id))
        c.execute("INSERT INTO red_file_decisions (red_file_id, at, actor, action, note, from_status, to_status) VALUES (?, ?, ?, ?, ?, ?, ?)",
                  (file_id, store.now(), "Demo analyst", action, note, row["status"], ACTIONS[action]))
        return _with_file(c, profile)
