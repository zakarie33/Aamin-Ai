"""Fixed Somali SMS templates. The model never writes customer-facing text.

`warning` is used when the evidence supports a strong concern. `caution` asks the customer to verify
and must not suggest that anyone committed fraud. Each text fits one 160-character SMS.
The Somali wording still needs review by a fluent speaker before any real use.
"""
_W, _C = "DIGNIIN AMNI: ", "XUSUUSIN AMNI: "
ALERTS = {
    "credential": ("warning", _W + "Fariin ayaa kaa codsanaysa PIN ama code. Cidna ha siin, xitaa qof sheeganaya shirkadda. La xidhiidh adeeg-bixiyahaaga.",
                   "A message asks for your PIN or code. Give it to no one, even someone claiming to be the company. Contact your provider."),
    "phishing": ("warning", _W + "Fariintu waxay wadataa link shaki leh. Ha furin, hana gelin PIN-kaaga. La xidhiidh adeeg-bixiyahaaga.",
                 "The message has a suspicious link. Do not open it or enter your PIN. Contact your provider."),
    "advance_fee": ("warning", _W + "Fariin abaal-marin ah ayaa lacag ama link wadata. Ha dirin lacag si aad abaal-marin u hesho. Marka hore hubi.",
                    "A prize message involves a payment or link. Do not send money to receive a prize. Verify first."),
    "impersonation": ("warning", _W + "Lama xaqiijin in fariintu ka timid adeeg-bixiyahaaga. Ha dirin lacag ama PIN. Wac lambarka rasmiga ah.",
                      "It is not confirmed that the message came from your provider. Send no money or PIN. Call the official number."),
    "refund_no_credit": ("warning", _W + "Lacagta fariintu sheegtay kuma jirto diiwaankaaga. Ha celin lacag ilaa aad ka hubiso adeeg-bixiyahaaga.",
                         "The money mentioned is not in your records. Do not return money until you check with your provider."),
    "refund_other_payer": ("caution", _C + "Qofka celinta codsaday kuma eka qofka lacagta soo diray. Ha celin ilaa adeeg-bixiyahaagu hubiyo.",
                           "The person asking for the refund does not match the one who paid. Do not return it until your provider checks."),
    "refund_unconfirmed": ("caution", _C + "Waxaa kuu yimid codsi lacag celin. Ha deg degin; adeeg-bixiyahaaga ka codso inuu hubiyo ka hor intaadan dirin.",
                           "You received a refund request. Do not rush; ask your provider to check before you send anything."),
    "payment_request": ("caution", _C + "Lacag ayaa lagaa codsaday. Ka hor intaadan dirin, si toos ah ula hadal qofka aad taqaan oo hubi.",
                        "You were asked for money. Before sending, speak directly to the person you know and verify."),
    "unmatched_payment": ("caution", _C + "Lacagta fariintu sheegtay weli lama xaqiijin. Hubi haraagaaga ka hor intaadan tallaabo qaadin.",
                          "The money mentioned is not confirmed yet. Check your balance before acting."),
    "unverified_claim": ("caution", _C + "Fariin aad heshay weli lama xaqiijin. Ha wadaagin PIN, hana furin link, ilaa aad ka hubiso adeeg-bixiyahaaga.",
                         "A message you received is not verified yet. Share no PIN and open no link until you check with your provider."),
    "model_concern": ("caution", _C + "Fariin aad heshay waxay u baahan tahay hubin. Ha dirin lacag ama PIN ilaa aad la xidhiidho adeeg-bixiyahaaga.",
                      "A message you received needs checking. Send no money or PIN until you contact your provider."),
}


def choose(risk, rules, results):
    """Pick the most specific alert the verified evidence supports, or None."""
    if risk == "low":
        return None
    severity = {s["code"]: s["severity"] for s in rules["signals"]}
    credit, origin = results["verify_credit"], results["trace_payment_origin"]
    if "credential_request" in severity:
        kind = "credential"
    elif severity.get("phishing_link") == "high":
        kind = "phishing"
    elif severity.get("advance_fee") == "high":
        kind = "advance_fee"
    elif "high" in (severity.get("impersonation"), severity.get("account_threat")):
        kind = "impersonation"
    elif "refund_request" in severity:
        kind = ("refund_no_credit" if credit["match"] is False else
                "refund_other_payer" if origin["payer_matches"] is False else "refund_unconfirmed")
    elif "payment_request" in severity:
        kind = "payment_request"
    elif credit["match"] is False or {"amount_conflict", "unsupported_currency"} & set(severity):
        kind = "unmatched_payment"
    elif set(severity) - {"urgency", "repeat_target"}:
        kind = "unverified_claim"
    elif rules["risk"] != risk:
        kind = "model_concern"
    else:
        return None  # only an unknown sender: worth a review, but no grounds to alarm the customer
    tone, text, english = ALERTS[kind]
    return {"type": kind, "tone": tone, "text": text, "english": english}
