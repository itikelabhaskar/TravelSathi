"""Prepare text before it reaches storage, search or the embedding service."""

import re
import unicodedata

# Match labelled booking references, then longer identifiers before shorter digit sequences.
# The label stays in the text. Keep this in sync with static/privacy.js.
_PATTERN = re.compile(
    r"(?P<email>[\w.+\u0900-\u0dff-]+@[\w\u0900-\u0dff-]+(?:\.[\w\u0900-\u0dff-]+)+)"
    r"|(?<![A-Za-z])(?:PNR|booking\s+ref(?:erence)?)(?![A-Za-z])(?:[\s:#.-]|no\b|number\b)*"
    r"(?P<pnr>[0-9](?:[\s.-]?[0-9]){9}|[A-Za-z0-9]{6})(?![A-Za-z0-9])"
    r"|(?P<phone>(?<![0-9])(?:\+?91[\s.-]?|0[\s.-]?)?[6-9](?:[\s.-]?[0-9]){9}(?![0-9]))"
    r"|(?P<identity>(?<![0-9])[0-9](?:[\s.-]?[0-9]){11,18}(?![0-9])"
    r"|(?<![A-Za-z0-9])(?:[A-Za-z]{5}[0-9]{4}[A-Za-z]|[A-Za-z][0-9]{7})(?![A-Za-z0-9]))"
    r"|(?P<bare>(?<![0-9])[0-5](?:[\s.-]?[0-9]){9}(?![0-9]))",
    re.IGNORECASE,
)
_TAGS = {"email": "[email]", "phone": "[phone]", "identity": "[ID]", "pnr": "[PNR]", "bare": "[PNR]"}


def normalize(text: str) -> str:
    """NFC and ASCII decimal digits for both reference phrases and queries."""
    text = unicodedata.normalize("NFC", text.strip())
    return "".join(str(unicodedata.decimal(ch)) if ch.isdecimal() else ch for ch in text)


def mask(text: str) -> str:
    text = normalize(text)
    out, last = [], 0
    for match in _PATTERN.finditer(text):
        kind = match.lastgroup
        start, end = match.span(kind)
        value = match.group(kind)
        # Keep common prose only. Booking codes can arrive in any letter case.
        if kind == "pnr" and value in {"status", "Status", "number", "Number", "failed", "Failed"}:
            continue
        out.append(text[last:start])
        out.append(_TAGS[kind])
        last = end
    out.append(text[last:])
    return "".join(out)
