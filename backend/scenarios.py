"""Synthetic fixtures. No real customer numbers, payment accounts or call recordings."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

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

# A message supplied by the user. It must not inherit an example's sender, reports or ledger.
OWN_MESSAGE = {
    "title": "Your own message", "customer": "DEMO-100", "device": "Basic phone", "sender": "", "sms": "", "amount": None,
    "verified_sender": False, "reports": 0, "call": False, "call_count": 0, "has_pending": False, "ledger": []}


def own_message_sender():
    """A new sender each time, so unrelated messages are never blamed on one sender."""
    return "UNKNOWN-" + uuid4().hex[:6].upper()


def list_scenarios():
    return [{"id": k, "title": v["title"], "description": v["description"], "device": v["device"],
             "sms": v["sms"], "amount": v["amount"]} for k, v in SCENARIOS.items()]

# One pass of the simulated telecom feed. Each entry is a scenario with synthetic overrides.
STREAM = [
    ("genuine_credit", {}),
    ("fake_refund", {}),
    ("uncertain_refund", {}),
    # The same sender approaches a second customer.
    ("fake_refund", {"title": "Fake refund, repeated sender", "customer": "DEMO-105", "amount": 85,
                     "sms": "Waxaan kuu diray $85 si khalad ah. Fadlan ii soo celi hadda."}),
    # Similar wording from a new sender.
    ("fake_refund", {"title": "Fake refund, recurring wording", "customer": "DEMO-106", "sender": "DEMO-905", "reports": 0,
                     "amount": 95, "sms": "Waxaan kuu diray $95 si khalad ah. Fadlan ii soo celi lacagta."}),
    ("uncertain_refund", {"title": "Refund request from the payer", "customer": "DEMO-107", "sender": "DEMO-713", "amount": 30,
                          "sms": "Lacagta $30 waxaan u diray lambar khaldan. Ma ii soo celin kartaa? Ii soo celi fadlan.",
                          "ledger": [{"id": "TX-04", "direction": "incoming", "amount": 30, "status": "completed", "counterparty": "DEMO-713"}]}),
    ("pin_request", {}),
    ("pin_request", {"title": "Unknown sender, ordinary message", "customer": "DEMO-108", "sender": "DEMO-906", "reports": 0,
                     "call": False, "sms": "Salaan, kulanku waa berri subaxnimo."}),
    # DEMO-901 again, with new customers and methods: its third and fourth separate incidents.
    ("pin_request", {"title": "PIN request, repeated sender", "customer": "DEMO-109", "sender": "DEMO-901", "reports": 3,
                     "sms": "Akoonkaaga waa la xirayaa caawa. Noo soo dir PIN-kaaga si aan u furno."}),
    ("pin_request", {"title": "Phishing link, repeated sender", "customer": "DEMO-110", "sender": "DEMO-901", "reports": 3, "call": False,
                     "sms": "Akoonkaaga waa la xiray. Guji http://furitaan.example si aad u furto."}),
]

def create_context(scenario_id, sms=None, amount=None, override_amount=False, overrides=None):
    import copy
    source = copy.deepcopy({**(OWN_MESSAGE if scenario_id == "own_message" else SCENARIOS[scenario_id]), **(overrides or {})})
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
