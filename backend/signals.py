"""Deterministic Somali/English SMS analysis: claimed amounts and scam indicators.

This is a transparent pattern baseline, not a trained model. All matching happens on
normalised text in which repeated letters are collapsed, so common Somali spelling variants
("wadaag"/"wadag", "sheeg"/"sheg") are equivalent. `_rx` collapses the patterns the same way.
"""
import re
import unicodedata

_HOMOGLYPHS = str.maketrans("аеорсухіѕ’‘`´", "aeopcyxis''''")
_REPEATED = re.compile(r"(?<!\\)([a-z])\1+")


def _collapse(text):
    return re.sub(r"([a-z])\1+", r"\1", text)


def _rx(pattern):
    # Never touches an escape such as \b that is followed by the same letter.
    return re.compile(_REPEATED.sub(r"\1", pattern))


def _clean(text):
    text = unicodedata.normalize("NFKC", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")  # zero-width characters
    return text.lower().translate(_HOMOGLYPHS)


def normalize(text):
    text = _clean(text)
    text = re.sub(r"\bp[\s.\-_*]?[i1!|][\s.\-_*]?n(?=\b|k)", "pin", text)
    text = re.sub(r"\b[o0][\s.\-_*]?t[\s.\-_*]?p\b", "otp", text)
    return _collapse(text)


_CLAUSE = _rx(r"[!?\n;]+|\.(?!\d)|,(?!\d)|\b(?:laakiin|laakin|hase yeeshee|but|however)\b")


def _clauses(text):
    return [c.strip() for c in _CLAUSE.split(text) if c and c.strip()]


# --- Amounts -----------------------------------------------------------------
_NUM = r"((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?)(?!\d|[.,]\d)"
_USD = [_rx(r"(?:\$|\busd)\s*" + _NUM + r"(k\b)?"),
        _rx(r"(?<![\d.,])" + _NUM + r"(k\b)?\s*-?(?:\$|usd\b|doolar|dollar)")]
_OTHER = [_rx(r"\b(?:slsh|sos|kes|etb)\s*" + _NUM + r"()"),
          _rx(r"(?<![\d.,])" + _NUM + r"()\s*-?(?:slsh|sos|kes|etb|birr|shilin|shilling|sh\b)")]
_CREDIT = _rx(r"\b(?:diray|dirtay|dirnay|direen|dirmay|heshay|helay|hesheen|shubay|shubnay|gashay|"
              r"sent|received|credited|deposited|transferred|paid)\b")
_BARE = [_rx(r"\b(?:diray|dirtay|heshay|helay|sent|received|credited|celi|return|refund)\s+(?:you\s+)?"
             r"(\d{1,6}(?:\.\d{1,2})?)(?![\d%:/*#-]|[.,]\d)(?!\s*(?:jeer|times|%))()"),
         _rx(r"(?<![\d.,*#-])(\d{1,6}(?:\.\d{1,2})?)()\s+(?:ayaan|ayaa|baan|baa)\s+"
             r"(?:kuu|kuugu|laguu|laguugu|soo|ku)\b")]
_BALANCE = _rx(r"\b(?:haraa\w*|balance)\b")
_WORDS = {_collapse(k): v for k, v in {
    "kow": 1, "hal": 1, "laba": 2, "labo": 2, "saddex": 3, "afar": 4, "shan": 5, "lix": 6, "toddoba": 7,
    "siddeed": 8, "sagaal": 9, "toban": 10, "labaatan": 20, "soddon": 30, "afartan": 40, "konton": 50,
    "lixdan": 60, "toddobaatan": 70, "siddeetan": 80, "sagaashan": 90, "boqol": 100, "kun": 1000,
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40,
    "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100,
    "thousand": 1000}.items()}
_WORD = "(?:" + "|".join(sorted(_WORDS, key=len, reverse=True)) + ")"
_WORD_USD = re.compile(rf"\b({_WORD}(?:[\s-]+(?:(?:iyo|and)\s+)?{_WORD})*)\s+dolar")


def _word_value(phrase):
    total = current = 0
    for token in re.split(r"[\s-]+", phrase):
        value = _WORDS.get(token)
        if value is None:
            continue
        if value == 1000:
            total, current = total + max(current, 1) * 1000, 0
        elif value == 100:
            current = max(current, 1) * 100
        else:
            current += value
    return float(total + current)


def extract_amounts(sms):
    """Every monetary amount in the message, in order. `claims_credit` marks 'money was sent' wording."""
    found = []
    for clause in _clauses(normalize(sms)):
        hits = {}

        def collect(patterns, currency):
            for pattern in patterns:
                for m in pattern.finditer(clause):
                    value = float(m.group(1).replace(",", "")) * (1000 if m.group(2) else 1)
                    hits.setdefault(m.start(1), (value, currency))
        collect(_USD, "USD")
        collect(_OTHER, "OTHER")
        for m in _WORD_USD.finditer(clause):
            hits.setdefault(m.start(1), (_word_value(m.group(1)), "USD"))
        if not hits:
            collect(_BARE, "USD")
        balance = bool(_BALANCE.search(clause))
        for _, (value, currency) in sorted(hits.items()):
            found.append({"value": value, "currency": currency, "balance": balance,
                          "claims_credit": bool(_CREDIT.search(clause)) and not balance,
                          "payment_request": bool(_PAY.search(_strip_statements(clause)))})
    return found


def resolve_amounts(sms, form_amount):
    """Decide which amounts the ledger must support. The SMS outranks the manually entered field."""
    amounts = [a for a in extract_amounts(sms) if not a["balance"]]
    usd = [a for a in amounts if a["currency"] == "USD"]
    refund = _is_refund(normalize(sms))
    claimed = [a["value"] for a in usd if a["claims_credit"]]
    if not claimed:
        claimed = [a["value"] for a in usd if refund or not a["payment_request"]][:1]
    if not amounts and form_amount is not None:
        claimed = [form_amount]
    conflict = (form_amount is not None and bool(amounts)
                and not any(abs(a["value"] - form_amount) < 0.001 for a in usd))
    return {"claimed": list(dict.fromkeys(claimed)), "sms_amounts": list(dict.fromkeys(a["value"] for a in usd)),
            "form_amount": form_amount, "conflict": conflict,
            "unsupported_currency": any(a["currency"] == "OTHER" for a in amounts)}


# --- Requests and negation ---------------------------------------------------
_W = r"[\w'$-]+"
_VERB_EN = (r"(?:send|give|share|tell|enter|type|provide|confirm|verify|reply|submit|forward|text|disclose|reveal|"
            r"pay|transfer|deposit|return|refund|click|open|tap|visit)")
_STEM_SO = r"(?:wadaag|dir|sheeg|qor|gel|gal|s|si|bix|keen|cel|fur|guj|riix|raac|tus|gudb|bixi|shub)"
_PROHIBIT = [
    # "ha (la) wadaagin", "hana bixin", "waa inaadan ... sheegin". "Ha ilaawin ..." (don't forget) is NOT protective.
    _rx(rf"\b(?:ha|hana|haba|yaan|yaanad|inaadan)\s+(?:(?!ilaaw|hilmaam|daahin|baqin|cabsan){_W}\s+){{0,3}}?"
        rf"{_STEM_SO}in\b(?:\s+ama\s+(?:{_W}\s+)?{_STEM_SO}in\b)*"),
    # "we will never ask you to ..."
    _rx(r"\b(?:ma|kuma|idinma)\s+(?:weydiin|waydiin|weydiino|codsan)\w*[^.!?,]*"),
    _rx(rf"\b(?:never|do not|don't|dont|must not|should not|shouldn't|will not|won't|cannot|avoid)\s+"
        rf"(?:(?!forget|hesitate|delay|fail|wait|worry){_W}\s+){{0,4}}?{_VERB_EN}(?:ing)?\b"
        rf"(?:\s*,?\s*or\s+{_VERB_EN}(?:ing)?\b)*"),
]
_STATEMENT = _rx(r"\b(?:i|we|he|she|they)(?:'ll|\s+will|\s+can|\s+have|\s+am\s+going\s+to)?\s+(?:send|pay|transfer)\b")


def _strip_statements(text):
    return _STATEMENT.sub(" ", text)


def _affirmative(text):
    """Remove prohibitions ('never share', 'ha wadaagin') so only actual requests remain."""
    for pattern in _PROHIBIT:
        text = pattern.sub(" ", text)
    return _strip_statements(text)


_CREDENTIAL = _rx(r"\bpin(?:-?(?:ka|kaaga|kaga|kaagii|kaagu|kiina|ku|kii|code|number|s))?\b|\bpassword\w*|\bpasscode\w*|"
                  r"\botp\b|\bcvv\b|\bfurah\w*\b(?!\s+(?:guri|gaari|albaab|xafiis))|\blambar\w*\s+(?:ka\s+)?sir\w*|"
                  r"\bsirta\s+(?:ah|akoon\w*)|\b(?:code|kood|koodh)(?:-?(?:ka|kaaga|kii))?\b")
_ASK = _rx(r"\b(?:dir|qor|sheeg|wadaag)(?:to|tid|i)?\b|\b(?:geli|gali)(?:so)?\b|\b(?:i|ii|na|noo)\s+sii\b|"
           r"\b(?:xaqiiji|bixi|gudbi|tus)(?:so)?\b|\bkeen(?:to)?\b|\b(?:baahan|garaac|jawaab)\w*|"
           r"\bwaa\s+(?:maxay|imisa)\b|\bwhat(?:'s|\s+is)\b|"
           r"\b(?:send|give|share|tell|enter|type|provide|confirm|verify|reply|submit|forward|text|need|require|disclose|reveal)\b")
_TO_SENDER = _rx(r"\b(?:ii|noo|inoo|nala|nagula|iigu|noogu|ila)\s+(?:soo\s+)?(?:dir|qor|sheeg|wadaag|gudbi|keen|sii|tus)(?:to|tid|i)?\b|"
                 r"\bsoo\s+(?:dir|qor|gudbi|sheeg)(?:to|tid)?\b|"
                 r"\b(?:send|give|tell|text|forward|share|provide|submit)\s+(?:it|them|that|this|us|me|to\s+us|to\s+me)\b|"
                 r"\breply\s+with\b")
_COERCE = _rx(rf"\b(?:if\s+you\s+(?:do\s+not|don't|dont|fail\s+to|refuse\s+to)|unless\s+you)\b[^.!?,]*\b{_VERB_EN}\b[^.!?,]*|"
              rf"\b(?:haddii|hadii|haddaadan|haddaanad)\b[^.!?,]*\b{_STEM_SO}in\b[^.!?,]*")
_EXCEPT = _rx(r"\bexcept\s+(?:to\s+|with\s+)?(?:me|us|our)\b|"
              r"\b(?:aniga|anaga|annaga|innaga)\s+(?:mooyee|mooyaane|maahee|oo\s+keliya|uun)\b")
_CONDITION = _rx(r"\b(?:if|haddii|hadii)\b")
_MONEY = _rx(r"\$|\blacag\w*|\bmoney\b|\bfee\b|\bdoolar\w*|\bdollar\w*|\busd\b")
_PAY = _rx(r"\b(?:bixi|dir|shub|wareeji)(?:so|to|tid)?\b|\b(?:pay|send|transfer|deposit)\b")


def _asks_credential(raw):
    if not _CREDENTIAL.search(raw):
        return False
    if _EXCEPT.search(raw):
        return True
    if any(_CREDENTIAL.search(m.group(0)) for m in _COERCE.finditer(raw)):
        return True
    for clause in _clauses(_affirmative(raw)):
        if _CREDENTIAL.search(clause) and _ASK.search(clause):
            return True
        # "Don't share your PIN with others, but send it to us": the object is implied from another clause.
        if _TO_SENDER.search(clause) and not (_MONEY.search(clause) or _REFUND.search(clause)
                                              or _CONDITION.search(clause)):
            return True
    return False


_REFUND = _rx(r"\bceli(?:so|sid)?\b|\bdib\s+(?:[\w'-]+\s+){0,3}dir\b|"
              r"\breturn\s+(?:it|the|my|me|this|that|money|funds|\$|\d)|"
              r"\brefund\s+(?:it|me|us|the|my|this|\$|\d)|\b(?:please|kindly|must|to|need|want)\s+(?:a\s+)?refund\b|"
              r"\b(?:send|pay|transfer)\s+(?:[\w'$.,-]+\s+){0,5}back\b|\breverse\s+(?:it|the)\b")
_MISTAKE = _rx(r"\b(?:qalad|khalad)\w*|\bby\s+mistake\b|\bmistakenly\b|\baccident\w*|\bin\s+error\b|"
               r"\bwrong\s+(?:number|account|person)\b")


def _is_refund(raw):
    text = _affirmative(raw)
    return bool(_REFUND.search(text) or (_MISTAKE.search(text) and (_MONEY.search(text) or _CREDIT.search(text))))


def is_refund(sms):
    return _is_refund(normalize(sms))


_THREAT = _rx(r"\b(?:akoon|akown|account|xisaab|sim|wallet|lambar)\w*\b[^.!?]{0,50}"
              r"\b(?:xiray|xirmay|xiran|xirnaan|xirayaa|xiri|xirmi|hakiyay|hakinayaa|joojiyay|joojinayaa|"
              r"block\w*|suspend\w*|lock\w*|clos(?:e|ed|ing)|disabled|deactivat\w*|limited)\b")
_PRIZE = _rx(r"\bguulays\w*|\bku\s+guul\w*|\babaal\w*|\bbakhtiyaa\w*|\b(?:you|have|you've)\s+won\b|"
             r"\bwinner\b|\bprize\b|\blottery\b|\b(?:hambalyo|congratulations)\b[^.?]{0,40}\$")
_ORG = r"(?:zaad|e-?dahab|evc|telesom|hormuud|somtel|golis|sahal|bank\w*|bangi\w*|customer\s+(?:care|service|support)|adeegga\s+macaamiisha)"
_IMPERSONATE = _rx(rf"\b(?:waa|ahay|nahay|socda|socdaa|tirsan|this\s+is|i\s+am|i'm|we\s+are|from|xafiiska|maamulka|shaqaal\w*|kooxda|team)"
                   rf"\s+(?:[\w'-]+\s+){{0,2}}?{_ORG}\b|\b{_ORG}\s+(?:ayaan|ayaanu|baan|baanu)\s+(?:ka\s+)?(?:socd\w*|ahay|nahay)\b|^\s*{_ORG}\s*:")
_ORG_SENDER = _rx(rf"{_ORG}|official")
_CLICK = _rx(r"\b(?:fur|guji|riix|gal|booqo|click|open|tap|visit)\b")
_URGENT = _rx(r"\b(?:degdeg|dhaqso|hadda|markiiba|urgent\w*|immediately|asap)\b")
_URL = re.compile(r"\b(?:h[tx]{2}ps?://|www\.)\S+|"
                  r"\b(?:[a-z0-9-]+\.)+(?:com|net|org|info|ly|so|me|co|io|app|xyz|top|site|online|click|link|shop|live|gl|gd)\b(?:/\S*)?")
_RISKY_URL = re.compile(r"(?:bit\.ly|tinyurl|t\.co/|goo\.gl|is\.gd|cutt\.ly|rb\.gy|xn--|@|://\d{1,3}(?:\.\d{1,3}){3})")


def detect(sms, sender="", verified=False):
    """Return content signals. Severity is the minimum concern each signal justifies alone."""
    raw = normalize(sms)
    text = _affirmative(raw)
    clauses = _clauses(text)
    urls = _URL.findall(re.sub(r"\s*\[\.\]\s*", ".", _clean(sms)))
    credential = _asks_credential(raw)
    refund = _is_refund(raw)
    threat = bool(_THREAT.search(raw))
    prize = bool(_PRIZE.search(raw))
    payment = not refund and any(_PAY.search(c) and _MONEY.search(c) for c in clauses)
    impersonation = not verified and bool(_IMPERSONATE.search(raw) or _ORG_SENDER.search(normalize(sender)))
    urgent = bool(_URGENT.search(raw))
    signals = []

    def add(code, severity, label):
        signals.append({"code": code, "severity": severity, "label": label})
    if credential:
        add("credential_request", "high", "Asks for a PIN, password or security code")
    if urls:
        risky = (credential or threat or prize or impersonation or any(_RISKY_URL.search(u) for u in urls)
                 or (not verified and bool(_CLICK.search(text))))
        add("phishing_link" if risky else "link", "high" if risky else "medium",
            "Suspicious link combined with other pressure or disguise" if risky else "Contains a link that was not checked")
    if prize:
        bait = payment or bool(urls)
        add("advance_fee" if bait else "prize_claim", "high" if bait else "medium",
            "Prize or reward that requires a payment or link" if bait else "Unsolicited prize or reward claim")
    if impersonation:
        strong = payment or threat or credential or bool(urls)
        add("impersonation", "high" if strong else "medium", "Claims to represent a provider but the sender is unverified")
    if threat:
        add("account_threat", "high" if payment else "medium", "Threatens account closure or suspension")
    if refund:
        add("refund_request", "medium", "Asks for money back or claims a mistaken payment")
    if payment:
        add("payment_request", "medium", "Asks the customer to send money")
    if verified and any(s["severity"] == "high" for s in signals):
        add("possible_spoofing", "high", "Verified sender name with scam content; the name may be spoofed")
    if urgent and signals:
        add("urgency", "low", "Uses urgent wording")
    return signals


def redact(text):
    """Mask phone-like numbers and typed credentials before text leaves this machine."""
    text = re.sub(r"(?i)\b(pin\S*|otp|password\S*|code|kood\S*)(\s*(?:is|waa|:|=)?\s*)\d{3,8}\b", r"\1\2[redacted code]", text)
    return re.sub(r"(?<![\w$,.])\+?\d(?:[\s()-]?\d){6,}(?!\w)", "[redacted number]", text)
