"""Runs one investigation end to end: live steps, cross-case memory, usage log and saved case."""
import logging
from threading import Lock
from uuid import uuid4

from . import reputation, store
from .agent import analyze

log = logging.getLogger("uvicorn.error")
_active, _lock = {}, Lock()


def new_case_id():
    return "AG-" + uuid4().hex[:8].upper()


def active_cases():
    """Running now in the current workspace."""
    with _lock:
        return [case for case, (_, path) in _active.items() if path == store.db_path()]


def busy(path):
    with _lock:
        return any(used == path for _, used in _active.values())


def reset():
    """Clear demo data unless an investigation could still write to it."""
    with _lock:
        if any(path == store.db_path() for _, path in _active.values()):
            return False
        store.reset()
        return True


def update_reputation(case):
    """Record what this case means for its sender. A problem here must not lose the finished investigation."""
    try:
        profile, change = reputation.sync(case["context"]["sender"])
        if case["analysis"]["risk"] != "high" or profile is None:
            return
        skipped = next((x["reason"] for x in profile["excluded"] if x["case_id"] == case["id"]), None)
        store.add_activity(case["id"], "reputation", {
            "sender": profile["sender"], "incidents": profile["incident_count"], "threshold": profile["threshold"],
            "counted": skipped is None, "reason": skipped, "spoofing": profile["spoofing"]})
        if change in {"created", "update"}:
            red_file = profile["red_file"]
            if change == "created":
                store.add_activity(case["id"], "red_file", {
                    "id": red_file["id"], "sender": profile["sender"], "incidents": profile["incident_count"], "spoofing": profile["spoofing"],
                    "case_ids": [i["case_id"] for i in profile["incidents"]][::-1], "patterns": [p["name"] for p in profile["patterns"]]})
            store.add_activity(case["id"], "provider_escalation", {
                "red_file_id": red_file["id"], "summary": red_file["escalations"][-1]["summary"], "delivery": "simulated"})
    except Exception:
        log.exception("Could not update the sender record")


def investigate(ctx, *, source, case_id=None, live=True):
    case_id = case_id or new_case_id()
    with _lock:
        _active[case_id] = (source, store.db_path())
    try:
        analysis = analyze(ctx, history=store.recent_records(), live=live,
                           emit=lambda kind, **data: store.add_activity(case_id, kind, data))
        used = analysis["usage"]
        if used:
            log.info("OpenRouter case=%s model=%s outcome=%s failure=%s requests=%s retries=%s latency_ms=%s", case_id,
                     used["model"], used["outcome"], used["failure_code"], used["requests"], used["retries"], used["latency_ms"])
        case = store.save(case_id, {**ctx, "source": source}, analysis)
        update_reputation(case)
        store.add_activity(case_id, "completed", {"status": case["status"], "risk": analysis["risk"]})
        return case
    except Exception:
        store.add_activity(case_id, "failed", {"message": "The investigation stopped unexpectedly."})
        raise
    finally:
        with _lock:
            _active.pop(case_id, None)
