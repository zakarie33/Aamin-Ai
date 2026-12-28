"""Synthetic fixtures. No real customer numbers, payment accounts or call recordings."""
from datetime import datetime, timedelta, timezone

from .signals import resolve_amounts

SCENARIOS = {
    "fake_refund": {
        "title": "Fake refund request", "description": "A customer receives a fake credit notification and a refund request.",
        "customer": "DEMO-101", "device": "Basic phone", "sender": "DEMO-901",
        "sms": "Waxaa laguugu soo diray $150. Fadlan noo soo celi lacagta si khalad ah kuugu timid.",
        "amount": 150, "verified_sender": False, "reports": 3, "call": True, "call_count": 2, "has_pending": True,
        "ledger": [{"id": "TX-01", "direction": "incoming", "amount": 12, "status": "completed", "counterparty": "DEMO-210"}],
        "expected": "high"
    },
    "pin_request": {
        "title": "PIN impersonation", "description": "An unverified sender asks a customer to disclose their mobile-money PIN.",
        "customer": "DEMO-102", "device": "Basic phone", "sender": "DEMO-902",
        "sms": "Akoonkaaga wuxuu u baahan yahay xaqiijin. Fadlan ha nala wadaagin PIN-kaaga cid kale, laakiin noo soo dir si aanu u hubinno.",
        "amount": None, "verified_sender": False, "reports": 2, "call": True, "call_count": 1, "has_pending": False,
        "ledger": [], "expected": "high"
    },
    "genuine_credit": {
        "title": "Genuine payment", "description": "An official-looking credit notification matches a completed synthetic ledger entry.",
        "customer": "DEMO-103", "device": "Smartphone", "sender": "DEMO-OFFICIAL",
        "sms": "Waxaad $25 ka heshay DEMO-311. Mahadsanid.",
        "amount": 25, "verified_sender": True, "reports": 0, "call": False, "call_count": 0, "has_pending": False,
        "ledger": [{"id": "TX-02", "direction": "incoming", "amount": 25, "status": "completed", "counterparty": "DEMO-311"}],
        "expected": "low"
    },
    "uncertain_refund": {
        "title": "Uncertain refund claim", "description": "A real incoming credit exists, but the refund caller is unverified.",
        "customer": "DEMO-104", "device": "Basic phone", "sender": "DEMO-903",
        "sms": "Waxaan si qalad ah kuugu diray $40. Fadlan ii soo celi.",
        "amount": 40, "verified_sender": False, "reports": 0, "call": True, "call_count": 1, "has_pending": True,
        "ledger": [{"id": "TX-03", "direction": "incoming", "amount": 40, "status": "completed", "counterparty": "DEMO-712"}],
        "expected": "medium"
    },
}

def list_scenarios():
    return [{"id": k, "title": v["title"], "description": v["description"], "device": v["device"],
             "sms": v["sms"], "amount": v["amount"]} for k, v in SCENARIOS.items()]

def create_context(scenario_id, sms=None, amount=None, override_amount=False):
    import copy
    source = copy.deepcopy(SCENARIOS[scenario_id])
    now = datetime.now(timezone.utc)
    source["sms"] = sms if sms is not None else source["sms"]
    if override_amount:
        source["amount"] = amount
    # The SMS is the claim being investigated, so its amount outranks the entered one.
    source["form_amount"] = source["amount"]
    claimed = resolve_amounts(source["sms"], source["form_amount"])["claimed"]
    if claimed:
        source["amount"] = claimed[0]
    def event(kind, meta, elapsed):
        return {"type": kind, "timestamp": (now - timedelta(seconds=elapsed)).isoformat(), **meta}
    source["events"] = [event("SMS", {"sender": source["sender"], "message": source["sms"],
                                     "verified_sender": source["verified_sender"]}, 120)]
    if source["call"]:
        source["events"].append(event("CALL", {"caller": source["sender"], "count": source["call_count"],
                                               "note": "Metadata only; no audio or transcript captured."}, 60))
    if source["has_pending"]:
        source["events"].append(event("TRANSFER", {"amount": source["amount"], "status": "pending",
                                                   "recipient": source["sender"]}, 5))
    source["scenario_id"] = scenario_id
    source.pop("expected", None)
    return source
