"""Indonesian wording for dates, times, numbers and report periods: the reverse of `parse_id`."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

DAYS = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")
MONTHS = (
    "Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September",
    "Oktober", "November", "Desember",
)  # fmt: skip
PERIOD_NAMES = {
    "Q1": "kuartal I", "Q2": "kuartal II", "Q3": "kuartal III", "Q4": "kuartal IV",
    "1H": "semester I", "2H": "semester II", "9M": "sembilan bulan pertama", "FY": "tahun buku",
}  # fmt: skip


def clock_text(value: dt.time | dt.datetime | str) -> str:
    """17.30, from a time or from "17:30"."""
    text = value if isinstance(value, str) else value.strftime("%H:%M")
    return text.replace(":", ".")


def short_date(value: dt.date) -> str:
    return f"{value.day} {MONTHS[value.month - 1]} {value.year}"


def long_date(value: dt.date) -> str:
    return f"{DAYS[value.weekday()]}, {short_date(value)}"


def decimal_text(value: float | Decimal, places: int = 2) -> str:
    """1234.5 -> "1.234,5": Indonesian separators, no trailing zeros."""
    text = f"{value:,.{places}f}".replace(",", "_").replace(".", ",").replace("_", ".")
    if "," in text:
        text = text.rstrip("0").rstrip(",")
    return text


def period_name(code: str, year: int | None = None) -> str:
    return f"{PERIOD_NAMES.get(code, code)} {year or ''}".strip()
