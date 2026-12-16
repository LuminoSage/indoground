"""Shared helpers for item generators."""

from __future__ import annotations

import datetime as dt
from fractions import Fraction

# Recorded as provenance.verified_on for generated items. Bump it whenever a generator's logic or
# wording changes, so the date says when the code that produced the gold was last checked.
GENERATED_ON = dt.date(2026, 12, 16)

# Generated ids start at 1001 so they never collide with seed and hand-written ids (0001-0999).
GENERATED_ID_START = 1001

REGISTERS = ("formal", "casual", "slang")


def generated_id(category: str, index: int) -> str:
    """`index` counts from 0: generated_id("waktu", 0) == "waktu-1001"."""
    number = GENERATED_ID_START + index
    if number > 9999:
        raise ValueError(f"{category}: generated id {number} does not fit in 4 digits")
    return f"{category}-{number:04d}"


def to_float(value: Fraction) -> float:
    return float(value)


def rupiah(amount: Fraction | int) -> str:
    """Format a whole rupiah amount the Indonesian way: Rp2.400.000."""
    value = Fraction(amount)
    if value.denominator != 1:
        raise ValueError(f"not a whole rupiah amount: {value}")
    return "Rp" + f"{int(value):,}".replace(",", ".")


def id_decimal(value: Fraction, places: int) -> str:
    """Format with a decimal comma, e.g. 8.4 with 2 places -> "8,40". Refuses to round."""
    scaled = value * 10**places
    if scaled.denominator != 1:
        raise ValueError(f"{value} needs more than {places} decimal places")
    whole, frac = divmod(abs(int(scaled)), 10**places)
    sign = "-" if value < 0 else ""
    if places == 0:
        return f"{sign}{whole}"
    return f"{sign}{whole},{frac:0{places}d}"
