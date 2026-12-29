"""Suspicious link checks on the text of a URL. Links are never opened, resolved or fetched.

`strong` reasons justify high risk alone; two `weak` ones together do as well. A link without any
reason is reported as unchecked, never as safe.
"""
import re
import unicodedata
from urllib.parse import urlsplit

_TLD = "com|net|org|info|ly|so|me|co|io|app|xyz|top|site|online|click|link|shop|live|gl|gd|example"
_FIND = re.compile(r"\bh[tx]{2}ps?://[^\s<>\"']+|\bwww\.[^\s<>\"']+|"
                   rf"(?<![@\w.-])(?:[\w-]+\.)+(?:(?:{_TLD})\b(?:[/?:][^\s<>\"']*)?|[a-z]{{2,24}}/[^\s<>\"']+)", re.I)
_SHORT = {"bit.ly", "tinyurl.com", "t.co", "goo.gl", "is.gd", "cutt.ly", "rb.gy", "ow.ly", "t.ly", "shorturl.at", "tiny.cc"}
_BRANDS = ("zaad", "edahab", "evcplus", "telesom", "hormuud", "somtel", "golis", "sahal", "dahabshiil", "premierbank",
           "salaambank", "paypal", "whatsapp", "facebook", "google")
_LURE = re.compile(r"(?:^|[-.])(?:login|signin|verify|verification|secure|account|wallet|update|confirm|unlock|pin|password|"
                   r"bonus|prize|gift|claim|reward|xaqiiji|furitaan|akoon)(?=$|[-.])")
_SECRET_PATH = re.compile(r"[/?&=._-](?:pin|password|otp|login|signin|verify|xaqiiji)(?=$|[/?&=._-])")
_APP = re.compile(r"\.(?:apk|exe|msi|scr|bat|jar)(?:$|[?#])")
_CHEAP = {"xyz", "top", "site", "online", "click", "link", "live", "shop", "icu", "buzz"}
_DIGITS = str.maketrans("013457", "oieast")
_SWAPPED = {b.translate(str.maketrans("l", "i")): b for b in _BRANDS}


def _brand(label):
    """(name, disguised) when a host label contains a known brand, also when written with digits, such as paypa1."""
    for piece in [label, *label.split("-")]:
        plain = piece.replace("-", "")
        for name in _BRANDS:
            if name in plain:
                return name, False
        swapped = plain.translate(_DIGITS).replace("l", "i")
        for shape, name in _SWAPPED.items():
            if shape in swapped:
                return name, True
    return None, False


def _inspect(raw, hidden):
    url = re.sub(r"(?i)^hxxp", "http", raw)
    if "://" not in url:
        url = "http://" + url
        plain_http = False  # no scheme was written, so nothing can be said about encryption
    else:
        plain_http = url.lower().startswith("http://")
    try:
        parts = urlsplit(url)
        host, port = (parts.hostname or "").rstrip("."), parts.port
    except ValueError:
        return {"host": "unreadable address", "strong": ["The address is malformed"], "weak": []}
    if not host:
        return None
    strong, weak = [], []
    labels, path = host.split("."), (parts.path + ("?" + parts.query if parts.query else "")).lower()
    main = labels[-2] if len(labels) > 1 else host
    if re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}", host) or ":" in host:
        strong.append("Uses a number instead of a site name")
    if host.removeprefix("www.") in _SHORT:
        strong.append("Shortened link that hides where it leads")
    if "xn--" in host or not host.isascii():
        strong.append("Uses look-alike letters from another alphabet")
    if parts.username is not None:
        strong.append("Hides the real site behind an @ sign")
    if _APP.search(path):
        strong.append("Downloads an app or program")
    if hidden:
        strong.append("Written in a disguised way")
    brand, disguised = next(((b, d) for b, d in map(_brand, labels[:-1]) if b), (None, False))
    if brand and (disguised or main.removeprefix("my") != brand):
        strong.append("Imitates a known company name")
    elif brand:
        weak.append("Uses a company name that is not confirmed as its official site")
    if _LURE.search(host) or _SECRET_PATH.search(path):
        (strong if _LURE.search(host) else weak).append("Address asks for a login, account or prize step")
    if plain_http:
        weak.append("Connection is not encrypted")
    if labels[-1] in _CHEAP:
        weak.append("Uses a web ending common in throwaway sites")
    if len(labels) > 4 or main.count("-") > 1:
        weak.append("Unusually long or complicated address")
    if port not in (None, 80, 443):
        weak.append("Uses an unusual port")
    return {"host": host[:80], "strong": strong, "weak": weak}


def analyze_links(sms):
    text = unicodedata.normalize("NFKC", sms)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    joined = re.sub(r"\s*[\[({]\s*(?:\.|dot)\s*[\])}]\s*", "\x00", text, flags=re.I)
    found, seen = [], set()
    for match in _FIND.finditer(joined.replace("\x00", ".")):
        raw = match.group(0).rstrip(".,;:!?)]}…")
        hidden = "\x00" in joined[match.start():match.end()] or raw.lower().startswith("hxxp")
        result = _inspect(raw, hidden)
        if result is None or raw.lower() in seen:
            continue
        seen.add(raw.lower())
        risky = bool(result["strong"]) or len(result["weak"]) > 1
        found.append({"host": result["host"], "suspicious": risky, "reasons": result["strong"] + result["weak"]})
        if len(found) == 10:
            break
    return found
