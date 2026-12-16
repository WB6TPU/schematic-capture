"""Engineering-notation value parsing (SPICE style).

Accepted: 4.7k, 100n, 2.2Meg, 1u, 1µ, 10m, 1e-6, 3.3, 4k7 (k as decimal point),
optionally followed by a unit word that is ignored (1kOhm, 10uF, 5V).
SPICE scale factors are case-insensitive; ``m`` is milli and ``meg`` is mega.
"""

from __future__ import annotations

import re

SCALE = {
    "t": 1e12,
    "g": 1e9,
    "meg": 1e6,
    "k": 1e3,
    "m": 1e-3,
    "u": 1e-6,
    "µ": 1e-6,
    "μ": 1e-6,
    "n": 1e-9,
    "p": 1e-12,
    "f": 1e-15,
    "mil": 25.4e-6,
}

_NUM = re.compile(
    r"""^\s*
    (?P<num>[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)
    (?P<scale>meg|mil|[tgkmunpfµμ])?
    (?P<rest>[a-zA-ZωΩ°]*)\s*$""",
    re.VERBOSE | re.IGNORECASE,
)

# "4k7" style: digits, a scale letter used as the decimal point, digits
_RKM = re.compile(r"^\s*(?P<a>\d+)(?P<scale>[rkmgRKMG])(?P<b>\d+)(?P<rest>[a-zA-ZΩ]*)\s*$")


def parse_value(text: str) -> float | None:
    """Return the numeric value of an engineering-notation string, or None."""
    if text is None:
        return None
    m = _NUM.match(text)
    if m:
        value = float(m.group("num"))
        scale = m.group("scale")
        if scale:
            value *= SCALE[scale.lower()]
        return value
    m = _RKM.match(text)
    if m:
        letter = m.group("scale").lower()
        factor = {"r": 1.0, "k": 1e3, "m": 1e6, "g": 1e9}[letter]
        return float(f"{m.group('a')}.{m.group('b')}") * factor
    return None


def is_valid_value(text: str) -> bool:
    return parse_value(text) is not None


def format_value(value: float) -> str:
    """Format a float in compact SPICE engineering notation."""
    if value == 0:
        return "0"
    for suffix, factor in (("T", 1e12), ("G", 1e9), ("Meg", 1e6), ("k", 1e3), ("", 1.0),
                           ("m", 1e-3), ("u", 1e-6), ("n", 1e-9), ("p", 1e-12), ("f", 1e-15)):
        if abs(value) >= factor * 0.9999999:
            return f"{value / factor:.6g}{suffix}"
    return f"{value:.6g}"
