"""Runs one investigation end to end: live steps, cross-case memory, usage log and saved case."""
import logging
from threading import Lock
from uuid import uuid4

from . import store
from .agent import analyze

log = logging.getLogger("uvicorn.error")
_active, _lock = {}, Lock()


def new_case_id():
    return "AG-" + uuid4().hex[:8].upper()


def active_cases():
    with _lock:
        return list(_active)


def reset():
    """Clear demo data unless an investigation could still write to it."""
    with _lock:
        if _active:
            return False
        store.reset()
        return True


def investigate(ctx, *, source, case_id=None):
    case_id = case_id or new_case_id()
    with _lock:
        _active[case_id] = source
    try:
        analysis = analyze(ctx, history=store.recent_records(),
                           emit=lambda kind, **data: store.add_activity(case_id, kind, data))
        used = analysis["usage"]
        if used:
            log.info("OpenRouter case=%s model=%s outcome=%s failure=%s requests=%s retries=%s latency_ms=%s", case_id,
                     used["model"], used["outcome"], used["failure_code"], used["requests"], used["retries"], used["latency_ms"])
        case = store.save(case_id, {**ctx, "source": source}, analysis)
        store.add_activity(case_id, "completed", {"status": case["status"], "risk": analysis["risk"]})
        return case
    except Exception:
        store.add_activity(case_id, "failed", {"message": "The investigation stopped unexpectedly."})
        raise
    finally:
        with _lock:
            _active.pop(case_id, None)
