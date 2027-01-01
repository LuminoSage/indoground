"""More ways to name a report period (layer 0.3, SPEC 11 step 4).

`parse_id.find_periods` also reads the answers of every published run, so it stays as it is. The
wordings here are for reading questions and reports only: "tiga bulan pertama 2026", "hingga akhir
September 2026", "dari awal tahun sampai Juni 2026", "kuartal III-2026", "3M26".
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from indoground.parse_id import MONTHS, ParsedPeriod, find_periods, normalize_text

_MONTH = "|".join(sorted(MONTHS, key=len, reverse=True))
_ENDS = r"maret|juni|september|desember"
_TO = r"(?:[-–—]|sampai(?:\s+dengan)?|hingga|s\.d\.|s/d|ke)"
_SINCE_JANUARY = {"maret": "Q1", "juni": "1H", "september": "9M", "desember": "FY"}
_RANGES = {
    (1, 3): "Q1", (4, 6): "Q2", (7, 9): "Q3", (10, 12): "Q4",
    (1, 6): "1H", (7, 12): "2H", (1, 9): "9M", (1, 12): "FY",
}  # fmt: skip
_FIRST_MONTHS = {
    "tiga": "Q1", "3": "Q1", "enam": "1H", "6": "1H", "sembilan": "9M", "9": "9M",
    "dua belas": "FY", "12": "FY",
}  # fmt: skip
_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4}
# "kuartal III-2026" and "9M/2026": the mark becomes a blank, so places in the text stay the same.
_JOINED = re.compile(
    r"(?i)\b((?:kuartal|triwulan|kwartal|tw|semester|paruh)\s*-?(?:iv|iii|ii|i|[1-4])"
    r"|[1-4]q|q[1-4]|(?:3|6|9|12)m|[12]h|h[12])\s?[-/]\s?(?=20\d{2}\b)"
)
_FIRST = re.compile(
    r"(?i)\b(?P<n>tiga|enam|sembilan|dua\s+belas|3|6|9|12)\s+bulan\s+(?:pertama|awal)"
    r"(?:\s+(?:di\s+|pada\s+)?(?:tahun\s+)?(?P<y>20\d{2})\b)?"
)
_FROM_JANUARY = re.compile(
    r"(?i)\b(?:(?:dari|sejak|mulai)\s+)?awal\s+(?:tahun\s+)?(?:(?P<y1>20\d{2})\s+)?(?:ini\s+)?"
    rf"{_TO}\s+(?:akhir\s+)?(?:\d{{1,2}}\s+)?(?P<mon>{_ENDS})(?:\s+(?P<y>20\d{{2}})\b)?"
)
_RANGE = re.compile(
    rf"(?i)\b(?:awal\s+|1\s+)?(?P<a>{_MONTH})(?:\s+(?P<y1>20\d{{2}}))?\s*{_TO}\s*"
    rf"(?:akhir\s+|\d{{1,2}}\s+)?(?P<b>{_MONTH})\b(?:\s+(?P<y>20\d{{2}})\b)?"
)
_UNTIL = re.compile(
    rf"(?i)\b(?:hingga|sampai(?:\s+dengan)?|s\.d\.|s/d|per)\s+(?:akhir\s+)?(?:\d{{1,2}}\s+)?"
    rf"(?P<mon>{_ENDS})\s+(?P<y>20\d{{2}})\b"
)
_SHORT = re.compile(r"\b(?P<n>3|12)M(?:\s?(?P<y>20\d{2})\b|'?(?P<yy>\d{2})\b)")
_TW = re.compile(
    r"(?i)\btw\s*-?(?P<q>iv|iii|ii|i|[1-4])\b(?:\s+(?:tahun\s+)?(?P<y>20\d{2})\b|'?(?P<yy>\d{2})\b)?"
)
_WHOLE_YEAR = re.compile(r"(?i)\b(?:sepanjang|selama|setahun(?:\s+penuh)?)\s+(?P<y>20\d{2})\b")
# "pada tahun 2025" is the whole year only when the sentence names no part of that year.
_PERHAPS_YEAR = re.compile(r"(?i)\b(?:pada|untuk|di|dalam)?\s*tahun\s+(?P<y>20\d{2})\b")
_SAME_AS = re.compile(r"(?i)\byang\s+sama\s*$")  # "periode yang sama tahun 2025"
_MORE_YEARS = re.compile(r"\s*(?:,|dan|serta|&)\s*(?P<y>20\d{2})\b(?!\s*(?:miliar|triliun|juta))")
_AGAIN = re.compile(
    r"(?i)\b(?:periode|kuartal|triwulan|semester)\s+yang\s+sama\s+(?:pada\s+|di\s+)?(?:tahun\s+)?"
    r"(?:(?P<y>20\d{2})\b|(?:lalu|sebelumnya)\b)"
    r"|\b(?:setahun\s+(?:sebelumnya|lalu)|tahun\s+(?:sebelumnya|lalu))\b"
)
_EXPLAINS = re.compile(r"^\s*(?:,\s*(?:yaitu|yakni|atau)\s+|\()\s*$", re.I)


def _year(match: re.Match[str]) -> int | None:
    groups = match.groupdict()
    for name in ("y", "y1"):
        if groups.get(name):
            return int(groups[name])
    return 2000 + int(groups["yy"]) if groups.get("yy") else None


def _more(text: str) -> Iterable[tuple[str, re.Match[str]]]:
    for match in _FIRST.finditer(text):
        yield _FIRST_MONTHS[re.sub(r"\s+", " ", match["n"].lower())], match
    for match in _RANGE.finditer(text):
        code = _RANGES.get((MONTHS[match["a"].lower()], MONTHS[match["b"].lower()]))
        if code:
            yield code, match
    for pattern in (_FROM_JANUARY, _UNTIL):
        for match in pattern.finditer(text):
            yield _SINCE_JANUARY[match["mon"].lower()], match
    for match in _SHORT.finditer(text):
        yield ("Q1" if match["n"] == "3" else "FY"), match
    for match in _TW.finditer(text):
        raw = match["q"].lower()
        yield f"Q{_ROMAN.get(raw) or int(raw)}", match
    for match in _WHOLE_YEAR.finditer(text):
        yield "FY", match


def _apart(period: ParsedPeriod, others: Iterable[ParsedPeriod]) -> bool:
    return all(p.end <= period.start or period.end <= p.start for p in others)


def _explained(periods: list[ParsedPeriod], text: str) -> list[ParsedPeriod]:
    """ "tiga bulan pertama 2026 (Januari–Maret)" is one mention."""
    merged: list[ParsedPeriod] = []
    for period in periods:
        last = merged[-1] if merged else None
        if last and last.code == period.code and _EXPLAINS.match(text[last.end : period.start]):
            year = last.year or period.year
            merged[-1] = ParsedPeriod(
                last.code, year, last.start, period.end, text[last.start : period.end]
            )
        else:
            merged.append(period)
    return merged


def find_report_periods(text: str) -> list[ParsedPeriod]:
    """Every report period named in the text, in order."""
    text = _JOINED.sub(lambda m: m[1] + " " * (len(m[0]) - len(m[1])), normalize_text(text))
    found = find_periods(text)
    found += [ParsedPeriod(code, _year(m), *m.span(), m[0]) for code, m in _more(text)]
    chosen: list[ParsedPeriod] = []
    for period in sorted(found, key=lambda p: (p.start - p.end, p.start)):  # the longest first
        if _apart(period, chosen):
            chosen.append(period)
    chosen = _explained(sorted(chosen, key=lambda p: p.start), text)
    for period in list(chosen):  # "sembilan bulan pertama 2026 dan 2025"
        match = _MORE_YEARS.match(text, period.end) if period.year else None
        if match:
            other = ParsedPeriod(period.code, int(match["y"]), *match.span("y"), match["y"])
            chosen += [other] if _apart(other, chosen) else []
    years = {p.year for p in chosen}
    for match in _PERHAPS_YEAR.finditer(text):
        whole = ParsedPeriod("FY", int(match["y"]), *match.span(), match[0])
        repeated = _SAME_AS.search(text[: match.start()])
        if whole.year not in years and not repeated and _apart(whole, chosen):
            chosen.append(whole)
    return sorted(chosen, key=lambda p: p.start)


def repeats(period: ParsedPeriod) -> bool:
    """ "periode yang sama 2025", "setahun sebelumnya": named by pointing at another period."""
    return bool(_AGAIN.match(period.text))


def dated_periods(
    text: str, year: int | None = None, last: ParsedPeriod | None = None
) -> list[ParsedPeriod]:
    """The periods of a sentence of a report, each with its year. One without takes the last year
    before it in the sentence, else `year`. "Periode yang sama 2025" repeats the one before it,
    which can be the `last` of the sentence before."""
    text = normalize_text(text)
    named = find_report_periods(text)
    years = [(m.start(), int(m[0])) for m in re.finditer(r"(?<!\d)20\d{2}(?!\d)", text)]
    found: list[ParsedPeriod] = []
    for period in named:
        before = [value for at, value in years if at < period.start]
        known = period.year or (before[-1] if before else year)
        if known:
            found.append(ParsedPeriod(period.code, known, period.start, period.end, period.text))
    for match in _AGAIN.finditer(text):
        earlier = [p for p in found if p.end <= match.start()] or ([last] if last else [])
        if not earlier or earlier[-1].year is None:
            continue
        said, code = match.groupdict().get("y"), earlier[-1].code
        before_that = int(said) if said else earlier[-1].year - 1
        again = ParsedPeriod(code, before_that, *match.span(), match[0])
        found += [again] if _apart(again, found) else []
    return sorted(found, key=lambda p: p.start)
