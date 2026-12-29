"""Cross-case memory: links the current incident to earlier unresolved or confirmed concerns.

Only structured facts leave this module. Earlier SMS text is never returned, so a malicious
message in one case cannot reach the model while it investigates another.
"""
import re

from .signals import normalize

SIMILARITY = 0.6
MIN_WORDS = 4
_RANK = {"low": 0, "medium": 1, "high": 2}


def _words(sms):
    text = re.sub(r"\bdemo-\w+", " ", normalize(sms))
    return frozenset(w for w in re.findall(r"[a-z']+", text) if len(w) > 1)


def record(case):
    """Compact form of a saved case, as used by `find_related`."""
    context = case["context"]
    return {"id": case["id"], "status": case["status"], "risk": case["analysis"]["risk"],
            "customer": context["customer"], "sender": context["sender"],
            "sms": normalize(context["sms"]), "words": _words(context["sms"])}


def _summary(rows, customer):
    return {"incidents": len(rows), "customers": len({r["customer"] for r in rows}),
            "other_customers": len({r["customer"] for r in rows} - {customer}),
            "senders": len({r["sender"] for r in rows}),
            "highest_risk": max((r["risk"] for r in rows), key=_RANK.get, default=None),
            "case_ids": [r["id"] for r in rows[:5]]}


def find_related(ctx, history):
    words = _words(ctx["sms"])
    seen, prior, duplicates = {(ctx["customer"], ctx["sender"], normalize(ctx["sms"]))}, [], 0
    for row in history:
        # Cleared and dismissed cases are not evidence against anyone.
        if row["risk"] == "low" or row["status"] in {"cleared", "dismissed"}:
            continue
        key = (row["customer"], row["sender"], row["sms"])
        if key in seen:  # the same event replayed is not a second incident
            duplicates += 1
            continue
        seen.add(key)
        prior.append(row)

    def similar(other):
        return (min(len(words), len(other)) >= MIN_WORDS
                and len(words & other) / len(words | other) >= SIMILARITY)

    def pick(test):
        return _summary([r for r in prior if test(r)], ctx["customer"])
    return {"same_sender": pick(lambda r: r["sender"] == ctx["sender"]),
            "similar_message": pick(lambda r: r["sender"] != ctx["sender"] and similar(r["words"])),
            "same_customer": pick(lambda r: r["customer"] == ctx["customer"]),
            "cases_searched": len(history), "duplicates_ignored": duplicates,
            "scope": "Earlier synthetic cases, excluding cleared and dismissed ones. Links are indicators, not proof."}
