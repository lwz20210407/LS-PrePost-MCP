"""Read ASCII decimal tokens emitted by LS-PrePost native tables."""

import math
import re

_DECIMAL = re.compile(r"[+-]?(?P<mantissa>[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


def parse_native_number(token: str) -> float:
    """Reject Python-only spellings and a nonzero measurement rounded to zero."""
    match = _DECIMAL.fullmatch(token) if isinstance(token, str) else None
    if not match:
        if isinstance(token, str) and re.fullmatch(r"[+-]?(?:nan|inf(?:inity)?)", token, re.ASCII | re.IGNORECASE):
            raise ValueError("Nonfinite native numeric token")
        raise ValueError("Invalid native numeric token")
    value = float(token)
    if not math.isfinite(value):
        raise ValueError("Nonfinite native numeric token")
    if value == 0 and re.search("[1-9]", match["mantissa"]):
        raise ValueError("Underflow in native numeric token")
    return value
