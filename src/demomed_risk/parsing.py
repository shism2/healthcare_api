"""Turn untrusted vitals into numbers, or None when they are missing or malformed."""

import math
import re

_BLOOD_PRESSURE = re.compile(r"\s*(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)\s*", re.ASCII)


def parse_number(value: object) -> float | None:
    """Accept finite, non-negative numbers and numeric strings such as "98.6"."""
    # bool is a subclass of int, so True would otherwise be read as 1.
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return None
    try:
        number = float(value)
    except (ValueError, OverflowError):
        return None
    return number if math.isfinite(number) and number >= 0 else None


def parse_blood_pressure(value: object) -> tuple[float, float] | None:
    """Parse "systolic/diastolic". A reading with only one side is invalid."""
    if not isinstance(value, str):
        return None
    match = _BLOOD_PRESSURE.fullmatch(value)
    return (float(match[1]), float(match[2])) if match else None
