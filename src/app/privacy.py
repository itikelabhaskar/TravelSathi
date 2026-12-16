"""Mask phone numbers, emails and PNRs before text is stored or embedded."""

import re
import unicodedata

_PATTERN = re.compile(
    r"(?P<email>[\w.+-]+@[\w-]+(?:\.[\w-]+)+)"
    r"|(?<![A-Za-z])PNR(?![A-Za-z])(?:[\s:#.-]|no\b)*(?P<pnr>\d(?:[\s-]?\d){9})(?!\d)"
    r"|(?P<phone>(?<!\d)(?:\+?91[\s-]?|0[\s-]?)?[6-9](?:[\s-]?\d){9}(?!\d))"
    r"|(?P<bare>(?<!\d)[0-5]\d{9}(?!\d))",
    re.IGNORECASE,
)


def _ascii_digits(text: str) -> str:
    """Same length as text, with every Unicode digit turned into 0-9, so one pattern covers all scripts."""
    return "".join(str(unicodedata.digit(c, c)) if c.isdigit() else c for c in text)


def mask(text: str) -> str:
    text = text.strip()
    out, last = [], 0
    for m in _PATTERN.finditer(_ascii_digits(text)):
        kind = m.lastgroup
        start, end = m.span(kind)
        out.append(text[last:start])
        out.append({"email": "[email]", "phone": "[phone]"}.get(kind, "[PNR]"))
        last = end
    out.append(text[last:])
    return "".join(out)
