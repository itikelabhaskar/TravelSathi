import pytest

from app.privacy import mask


@pytest.mark.parametrize(
    "raw, masked",
    [
        ("call 9876543210", "call [phone]"),
        ("+91 98765 43210 pls", "[phone] pls"),
        ("PNR 2458916302", "PNR [PNR]"),
        ("pnr: 9458916302 ok", "pnr: [PNR] ok"),
        ("PNR: 245-8916302", "PNR: [PNR]"),
        ("pnr no 245 8916302", "pnr no [PNR]"),
        ("ticket 2458916302", "ticket [PNR]"),
        ("a.b@c.in", "[email]"),
        ("mail me at raj_k+x@mail.example.com now", "mail me at [email] now"),
        ("12622 B3 360 minutes", "12622 B3 360 minutes"),
        ("फोन ९८७६५४३२१०", "फोन [phone]"),
        ("987-654-3210", "[phone]"),
        ("98 76 54 32 10", "[phone]"),
        ("+91 98765 4 3210", "[phone]"),
        ("+91-98765-43210", "[phone]"),
        ("91 98765 43210 and 0 98765 43210", "[phone] and [phone]"),
        ("९८ ७६ ५४ ३२ १०", "[phone]"),
        ("९८७-६५४-३२१०", "[phone]"),
        ("fare 1450 and 520", "fare 1450 and 520"),
        ("  padded  ", "padded"),
        ("no digits here", "no digits here"),
    ],
)
def test_mask(raw, masked):
    assert mask(raw) == masked
