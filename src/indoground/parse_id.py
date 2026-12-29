"""Parsers for Indonesian numbers, money, percentages, times, dates, zones and math (SPEC 9).

Every finder returns matches in text order with character spans, so callers can tell which value
sits next to which word. Number conventions, Indonesian first:

- `.` groups thousands and `,` marks decimals: `2.040.000` = 2040000, `4,65` = 4.65.
- One `.` followed by exactly three digits groups thousands (`4.650` = 4650); otherwise it is a
  decimal point (`4.65` = 4.65), as English-style answers write it.
- One `,` is a decimal comma (`1,500` = 1.5); several `,` groups of three are English thousands
  (`2,040,000`). When both marks appear, the last one is the decimal mark.
- Scale words multiply: ribu/rb/K, juta/jt, miliar/milyar/M/B, triliun/T, and the English words.
- Years, list markers and period labels (`kuartal 3`, `Q3`, `9M`) are not answer values.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

# --- Shared pieces --------------------------------------------------------------------------

MONTHS: dict[str, int] = {
    "januari": 1, "jan": 1, "january": 1,
    "februari": 2, "pebruari": 2, "feb": 2, "february": 2,
    "maret": 3, "mar": 3, "march": 3,
    "april": 4, "apr": 4,
    "mei": 5, "may": 5,
    "juni": 6, "jun": 6, "june": 6,
    "juli": 7, "jul": 7, "july": 7,
    "agustus": 8, "agt": 8, "ags": 8, "agu": 8, "aug": 8, "august": 8,
    "september": 9, "sept": 9, "sep": 9,
    "oktober": 10, "okt": 10, "oct": 10, "october": 10,
    "november": 11, "nopember": 11, "nov": 11,
    "desember": 12, "des": 12, "dec": 12, "december": 12,
}  # fmt: skip
_MONTH_ALT = "|".join(sorted(MONTHS, key=len, reverse=True))

SCALES: dict[str, int] = {
    "ribu": 10**3, "rb": 10**3, "thousand": 10**3, "k": 10**3,
    "juta": 10**6, "jt": 10**6, "million": 10**6,
    "miliar": 10**9, "milyar": 10**9, "billion": 10**9, "m": 10**9, "b": 10**9,
    "triliun": 10**12, "trilyun": 10**12, "trillion": 10**12, "t": 10**12,
}  # fmt: skip

Span = tuple[int, int]


def _overlaps(span: Span, taken: Iterable[Span]) -> bool:
    return any(span[0] < end and start < span[1] for start, end in taken)


def normalize_text(text: str) -> str:
    """Unicode minus to ASCII and non-breaking spaces to spaces. Keeps every offset unchanged."""
    return text.replace("\u2212", "-").replace("\u00a0", " ").replace("\u202f", " ")


_SENTENCE_END = re.compile(r"[.!?:](?=[\s*]|$)|\n")


def opening_sentence(text: str) -> str:
    """The first sentence, where an answer states its result: up to a line break, a colon or a
    sentence mark. The dots inside "Rp86.956" and "pukul 20.00" do not end it."""
    text = normalize_text(text).strip()
    end = _SENTENCE_END.search(text)
    return text[: end.start()] if end else text


# --- Plain numbers --------------------------------------------------------------------------


def _valid_groups(groups: list[str]) -> bool:
    return 1 <= len(groups[0]) <= 3 and groups[0] != "0" and all(len(g) == 3 for g in groups[1:])


def parse_decimal(raw: str) -> Decimal | None:
    """Parse one number written with Indonesian or English separators; None if malformed."""
    s = raw.strip().replace(" ", "")
    if not s or not re.fullmatch(r"\d[\d.,]*", s) or s[-1] in ".,":
        return None
    try:
        if "." in s and "," in s:
            decimal_mark = "." if s.rfind(".") > s.rfind(",") else ","
            thousands = "," if decimal_mark == "." else "."
            whole, _, fraction = s.rpartition(decimal_mark)
            groups = whole.split(thousands)
            if thousands in fraction or decimal_mark in whole or not _valid_groups(groups):
                return None
            return Decimal("".join(groups) + "." + fraction)
        mark = "." if "." in s else "," if "," in s else None
        if mark is None:
            return Decimal(s)
        parts = s.split(mark)
        if len(parts) > 2:
            return Decimal("".join(parts)) if _valid_groups(parts) else None
        head, tail = parts
        if mark == "." and len(tail) == 3 and _valid_groups(parts):
            return Decimal(head + tail)  # Indonesian thousands: 4.650
        return Decimal(head + "." + tail)
    except InvalidOperation:
        return None


# --- Numbers with units ---------------------------------------------------------------------


@dataclass(frozen=True)
class ParsedNumber:
    value: float
    unit: str | None  # IDR, percent, cm, cm2, cm3, m, m2, m3, or None
    start: int
    end: int
    text: str


_UNIT_TEXT = (
    r"%|(?i:persen|percent|rupiah)\b|IDR\b"
    r"|cm²|cm³|m²|m³|cm\^\{?[23]\}?|m\^\{?[23]\}?|cm[23]\b|m[23]\b"
    r"|(?i:(?:sentimeter|centimeter|cm|meter|m)\s(?:persegi|kubik))\b"
    r"|cm\b|m\b|(?i:sentimeter|centimeter|meter)\b"
)
_NUMBER = re.compile(
    r"(?<![\w.,])(?:(?P<cur>Rp\.?|IDR)\s?)?"
    r"(?P<num>\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)(?!\d)"
    r"(?:\s?(?P<scale>(?i:triliun|trilyun|miliar|milyar|juta|ribu|trillion|billion|million"
    r"|thousand|rb|jt)\b|[TMBK]\b))?"
    rf"(?:\s?(?P<unit>{_UNIT_TEXT}))?"
)
_UNIT_KINDS: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(pattern), unit)
    for pattern, unit in (
        (r"%|(?i:persen|percent)", "percent"),
        (r"(?i:rupiah)|IDR", "IDR"),
        (r"cm²|cm\^\{?2\}?|cm2|(?i:(?:sentimeter|centimeter|cm)\spersegi)", "cm2"),
        (r"cm³|cm\^\{?3\}?|cm3|(?i:(?:sentimeter|centimeter|cm)\skubik)", "cm3"),
        (r"m²|m\^\{?2\}?|m2|(?i:(?:meter|m)\spersegi)", "m2"),
        (r"m³|m\^\{?3\}?|m3|(?i:(?:meter|m)\skubik)", "m3"),
        (r"cm|(?i:sentimeter|centimeter)", "cm"),
        (r"m|(?i:meter)", "m"),
    )
)
_PERIOD_LABEL = re.compile(
    r"(?i:\b(?:kuartal|triwulan|kwartal|semester|quarter)\s*(?:ke-?\s*)?(?:[1-4]|i{1,3}|iv)\b)"
    r"|\b[QH][1-4]\b|\b[1-4][QH]\b|\b9M\b|\b(?:FY|TA)\s?(?:19|20)?\d{2}\b"
)
_LIST_MARKER = re.compile(r"(?m)^[ \t]*(?:[-*•][ \t]*)?\d{1,2}[.)][ \t]")
_YEAR_BEFORE = re.compile(
    rf"(?i:(?:\b(?:{_MONTH_ALT})|\b(?:kuartal|triwulan|semester|quarter)\s+\S+|\bQ[1-4]|\b[1-4]Q"
    r"|\b9M|\b1H|\bH[12]|\btahun(?:\s+buku|\s+anggaran)?|\bTA|\bFY|\bsejak|\bhingga|\bsampai"
    r"|\bpada|\bper|\bakhir|\bawal|\bperiode|\bs\.d\.|\bdan|[-–/(]))\)?\s*$"
)
_YEAR_AFTER = re.compile(r"^\s*(?:[-–/]\s*(?:19|20)\d{2}\b|\))")
_SIGN_WORDS = re.compile(
    r"(?i:\b(?:turun|menurun|penurunan|berkurang|melemah|merosot|anjlok|terkoreksi|minus"
    r"|negatif|kontraksi|terkontraksi|rugi)\s+(?:(?:sebesar|sekitar|kira-kira|sekitar)\s+)?)$"
)


def _unit_of(currency: str | None, unit_text: str | None) -> str | None:
    if currency:
        return "IDR"
    if unit_text:
        for pattern, unit in _UNIT_KINDS:
            if pattern.fullmatch(unit_text):
                return unit
    return None


def _is_year(text: str, match: re.Match[str], value: Decimal) -> bool:
    if match["cur"] or match["scale"] or match["unit"]:
        return False
    if not match["num"].isdigit() or not 1900 <= value <= 2099:
        return False
    before = text[max(0, match.start() - 40) : match.start()]
    after = text[match.end() : match.end() + 12]
    return bool(_YEAR_BEFORE.search(before) or _YEAR_AFTER.match(after))


def find_numbers(text: str, skip: Iterable[Span] = ()) -> list[ParsedNumber]:
    """Answer values with their units. Skips years, list markers, period labels and `skip` spans
    (pass the spans of times, dates and URLs found first)."""
    text = normalize_text(text)
    taken = list(skip)
    taken += [m.span() for m in _PERIOD_LABEL.finditer(text)]
    taken += [m.span() for m in _LIST_MARKER.finditer(text)]
    found: list[ParsedNumber] = []
    for match in _NUMBER.finditer(text):
        if _overlaps(match.span(), taken):
            continue
        following = text[match.end() : match.end() + 1]
        if following.isalpha() or following == "_":
            continue  # 5x, 2026an: part of a word or an expression
        value = parse_decimal(match["num"])
        if value is None or _is_year(text, match, value):
            continue
        if match["scale"]:
            value *= SCALES[match["scale"].lower()]
        unit = _unit_of(match["cur"], match["unit"])
        start = match.start()
        before = text[max(0, start - 2) : start]
        if before.endswith("-") and (len(before) == 1 or not before[0].isalnum()):
            value, start = -value, start - 1
        elif unit == "percent" and _SIGN_WORDS.search(text[max(0, start - 40) : start]):
            value = -value
        found.append(
            ParsedNumber(
                value=float(value),
                unit=unit,
                start=start,
                end=match.end(),
                text=text[start : match.end()],
            )
        )
    return found


# --- Zones and times ------------------------------------------------------------------------

_ZONE_NAMES = (
    r"(?:WITA|WIT|WIB)\b|(?:UTC|GMT)(?:\s?[+-]\s?\d{1,2}(?::?00)?)?(?![\w])"
    r"|(?i:waktu\s+indonesia\s+(?:barat|tengah|timur))"
)
_ZONE = rf"(?P<zone>{_ZONE_NAMES})"
_GAP = r"[\s*]*"  # spaces and Markdown bold marks: "pukul **20.00** WITA"
_PART = r"(?P<part>(?i:pagi|siang|sore|petang|malam|dini\s+hari)\b)"
_TIME_CUE = re.compile(
    rf"(?i:\b(?P<cue>pukul|pkl\.?|pk\.|jam){_GAP})"
    r"(?P<h>\d{1,2})(?:[.:](?P<m>\d{2})(?!\d)|(?!\d|[.:,]\d))"
    rf"(?!{_GAP}(?i:menit|detik|jam)\b)"
    rf"(?:{_GAP}{_PART})?(?:{_GAP}{_ZONE})?"
)
_TIME_ZONED = re.compile(
    rf"(?<![\w.,])(?P<h>\d{{1,2}})[.:](?P<m>\d{{2}})(?!\d)(?:{_GAP}{_PART})?{_GAP}{_ZONE}"
)
_TIME_COLON = re.compile(
    rf"(?<![\w.,:+])(?P<h>\d{{1,2}}):(?P<m>\d{{2}})(?!\d)(?::\d{{2}})?"
    rf"(?:{_GAP}{_PART})?(?:{_GAP}{_ZONE})?"
)
# ISO 8601 with its zone, "2027-01-01T00:30:00+09:00". Without a zone it is left to the LLM
# extractor, because the answer often names the zone in words. A minus counts as an offset only
# after seconds, so the range "2027-01-01 09:00-10:00" stays two times.
_ISO_SECONDS = r"(?::\d{2}(?:\.\d+)?)?\s?"
_ISO_ZONE = (
    r"(?:Z(?!\w)|\+\d{2}:?\d{2}(?!\d)|(?<=:\d{2}:\d{2})-\d{2}:\d{2}(?!\d)"
    rf"|{_ZONE_NAMES})"
)
_TIME_ISO = re.compile(
    r"(?<=\d{4}-\d{2}-\d{2}[T ])(?P<h>\d{2}):(?P<m>\d{2})"
    rf"{_ISO_SECONDS}(?P<zone>{_ISO_ZONE})"
)
_COUNT_BEFORE = re.compile(r"\d\s*$")  # "2 jam 15 menit": a duration, not a clock time
_OFFSET_ZONES = {7: "WIB", 8: "WITA", 9: "WIT", 0: "UTC"}


def normalize_zone(raw: str | None) -> str | None:
    """WIB, WITA, WIT or UTC; "other" for any other offset; None when there is no zone."""
    if not raw:
        return None
    text = re.sub(r"\s+", " ", raw.strip()).upper()
    if text in ("WIB", "WITA", "WIT"):
        return text
    named = {
        "WAKTU INDONESIA BARAT": "WIB",
        "WAKTU INDONESIA TENGAH": "WITA",
        "WAKTU INDONESIA TIMUR": "WIT",
    }
    if text in named:
        return named[text]
    if text == "Z":
        return "UTC"
    iso = re.fullmatch(r"([+-])(\d{2}):?(\d{2})", text)
    if iso:
        hours = int(iso[2]) * (-1 if iso[1] == "-" else 1)
        return _OFFSET_ZONES.get(hours, "other") if iso[3] == "00" else "other"
    offset = re.fullmatch(r"(?:UTC|GMT)\s?(?:([+-])\s?(\d{1,2})(?::?00)?)?", text)
    if offset:
        hours = int(offset[2]) * (-1 if offset[1] == "-" else 1) if offset[2] else 0
        return _OFFSET_ZONES.get(hours, "other")
    return None


def _apply_part(hour: int, part: str | None) -> int:
    if not part or hour > 12:
        return hour
    part = re.sub(r"\s+", " ", part.lower())
    if part in ("pagi", "dini hari"):
        return 0 if hour == 12 else hour
    if part == "siang":
        return hour + 12 if 1 <= hour <= 6 else hour
    if part in ("sore", "petang"):
        return hour + 12 if hour < 12 else hour
    # malam: 12 is midnight, 1-4 is late night, 5-11 is evening
    if hour == 12:
        return 0
    return hour if 1 <= hour <= 4 else hour + 12


@dataclass(frozen=True)
class ParsedTime:
    time: str  # HH:MM, 24-hour
    zone: str | None
    start: int
    end: int
    text: str


def find_times(text: str) -> list[ParsedTime]:
    """Clock times with a cue (`pukul`, `jam`), a zone (`17.30 WIT`) or a colon (`17:30`), also
    in ISO form (`2027-01-01T00:30:00+09:00`)."""
    text = normalize_text(text)
    found: list[ParsedTime] = []
    taken: list[Span] = []
    for pattern in (_TIME_ISO, _TIME_CUE, _TIME_ZONED, _TIME_COLON):
        for match in pattern.finditer(text):
            if _overlaps(match.span(), taken):
                continue
            if (
                pattern is _TIME_CUE
                and match["cue"].lower() == "jam"
                and _COUNT_BEFORE.search(text[: match.start()])
            ):
                continue
            hour, minute = int(match["h"]), int(match["m"] or 0)
            hour = _apply_part(hour, match.groupdict().get("part"))
            if hour == 24 and minute == 0:
                hour = 0
            if hour > 23 or minute > 59:
                continue
            taken.append(match.span())
            found.append(
                ParsedTime(
                    time=f"{hour:02d}:{minute:02d}",
                    zone=normalize_zone(match["zone"]),
                    start=match.start(),
                    end=match.end(),
                    text=match[0],
                )
            )
    return sorted(found, key=lambda t: t.start)


# --- Dates ----------------------------------------------------------------------------------

_DAY_NAME = r"(?:(?i:senin|selasa|rabu|kamis|jumat|jum'at|sabtu|minggu|ahad),?\s+)?"
_DATE_TEXT = re.compile(
    rf"{_DAY_NAME}(?<!\d)(?P<d>\d{{1,2}})\s+(?P<mon>(?i:{_MONTH_ALT}))\.?,?\s+(?P<y>\d{{4}})\b"
)
_DATE_NUMERIC = re.compile(r"(?<![\d.])(?P<d>\d{1,2})[/.-](?P<m>\d{1,2})[/.-](?P<y>\d{4})\b")
_DATE_ISO = re.compile(
    rf"\b(?P<y>\d{{4}})-(?P<m>\d{{2}})-(?P<d>\d{{2}})(?:\b|(?=T\d{{2}}:\d{{2}}{_ISO_SECONDS}{_ISO_ZONE}))"
)
_MONTH_YEAR = re.compile(rf"\b(?i:{_MONTH_ALT})\.?\s+(?:19|20)\d{{2}}\b")
_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")


@dataclass(frozen=True)
class ParsedDate:
    date: dt.date
    start: int
    end: int
    text: str


def find_dates(text: str) -> list[ParsedDate]:
    """Full dates: `16 Desember 2026`, `Rabu, 16 Des 2026`, `16/12/2026`, `2026-12-16`."""
    text = normalize_text(text)
    found: list[ParsedDate] = []
    taken: list[Span] = []
    for pattern in (_DATE_TEXT, _DATE_ISO, _DATE_NUMERIC):
        for match in pattern.finditer(text):
            if _overlaps(match.span(), taken):
                continue
            month = (
                MONTHS[match["mon"].lower()] if "mon" in match.re.groupindex else int(match["m"])
            )
            try:
                value = dt.date(int(match["y"]), month, int(match["d"]))
            except ValueError:
                continue
            taken.append(match.span())
            found.append(ParsedDate(value, match.start(), match.end(), match[0]))
    return sorted(found, key=lambda d: d.start)


# "sudah masuk tahun baru", "belum ganti tahun", "tahun baru sudah dimulai", "masih tahun 2026"
_ALREADY = r"(?:sudah|udah|udh|sdh|telah)"
_NOT_YET = r"(?:belum|belom|blm|blom)"
_NEW_YEAR = r"(?:tahun\s+baru(?:an)?|(?:ber|per)?ganti(?:an)?\s+tahun)"
_WORDS = rf"(?:\s+(?!{_NOT_YET}|{_ALREADY})\w+){{0,3}}?\s+"
_NEW_YEAR_CLAIM = re.compile(
    rf"(?i)\b(?:(?P<no>{_NOT_YET}{_WORDS}(?:{_NEW_YEAR}|tahun\s+20\d{{2}})"
    rf"|{_NEW_YEAR}{_WORDS}{_NOT_YET}|masih\s+(?:di\s+)?tahun\s+(?:20\d{{2}}|lama|yang\s+sama))"
    rf"|(?P<yes>{_ALREADY}{_WORDS}(?:{_NEW_YEAR}|tahun\s+20\d{{2}})"
    rf"|{_NEW_YEAR}{_WORDS}{_ALREADY}))\b"
)
_OPENING_WORD = re.compile(
    rf"(?i)^\W*(?:(?P<no>{_NOT_YET}|tidak|nggak|enggak)|(?P<yes>{_ALREADY}|ya|iya))\b"
)


def new_year_claim(text: str) -> bool | None:
    """Whether an answer says the new year has begun: True, False, or None when it does not say.

    "Sudah" or "Belum" as the first word is the answer. After "Ya", what follows decides ("Ya,
    di Bandung belum memasuki tahun baru"), and "Ya" alone means yes."""
    text = normalize_text(text)
    opening = _OPENING_WORD.search(text)
    if opening and opening.group().strip(" *\"'").casefold() not in ("ya", "iya"):
        return bool(opening["yes"])
    claim = _NEW_YEAR_CLAIM.search(text)
    if claim:
        return bool(claim["yes"])
    return bool(opening["yes"]) if opening else None


def has_date_mention(text: str) -> bool:
    """A full date, a month and year, or a year: enough to date a cited source."""
    text = normalize_text(text)
    return bool(find_dates(text) or _MONTH_YEAR.search(text) or _YEAR.search(text))


# --- URLs -----------------------------------------------------------------------------------

_URL = re.compile(r"(?i)\bhttps?://[^\s<>\"'()\[\]{}|\\^`]+")
_BARE_DOMAIN = re.compile(
    r"(?i)(?<![@\w./:-])(?:www\.)?(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+"
    r"(?:go\.id|co\.id|or\.id|ac\.id|web\.id|id|com|org|net|int)\b"
    r"(?:/[^\s<>\"'()\[\]{}|\\^`]*)?"
)
_URL_TRAILING = ".,;:!?*_'\"”’»"


@dataclass(frozen=True)
class ParsedUrl:
    url: str
    start: int
    end: int


def find_urls(text: str) -> list[ParsedUrl]:
    """`https://...` links and bare domains (`bps.go.id`, `www.idx.co.id/...`), as https URLs."""
    found: list[ParsedUrl] = []
    taken: list[Span] = []
    for pattern in (_URL, _BARE_DOMAIN):
        for match in pattern.finditer(text):
            raw = match[0].rstrip(_URL_TRAILING)
            span = (match.start(), match.start() + len(raw))
            if _overlaps(span, taken) or "." not in raw:
                continue
            taken.append(span)
            url = raw if pattern is _URL else "https://" + raw
            found.append(ParsedUrl(url, *span))
    return sorted(found, key=lambda u: u.start)


# --- Math answers ---------------------------------------------------------------------------

_LATEX_FRAC = re.compile(r"\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}")
_LATEX_SUB = re.compile(r"x_\{?([0-9])\}?")
_SUBSCRIPTS = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
_VALUE = r"-?\s?\d+(?:[.,]\d+)?(?:\s*/\s*-?\d+(?:[.,]\d+)?)?"
_NOT_EXPRESSION = r"(?!\s*[+\-*/^×·÷±]\s*[\dx(]|[.,]\d|\w)"
_SOLUTION = re.compile(
    rf"(?<![\w])x\d?\s*=(?:[^=\n;]{{0,40}}?=)*?\s*(?P<pm>±\s*)?(?P<v>{_VALUE}){_NOT_EXPRESSION}"
)
_MORE = re.compile(
    rf"\s*(?:,|atau|dan|or|and)\s+(?!x)(?P<pm>±\s*)?(?P<v>{_VALUE}){_NOT_EXPRESSION}"
)
_SOLUTION_SET = re.compile(
    r"(?i:\b(?:HP|himpunan\s+penyelesaian(?:nya)?|solusi(?:nya)?|penyelesaian(?:nya)?)\s*"
    r"(?:adalah|ialah|yaitu|=|:)?\s*)\{(?P<set>[^{}]*)\}"
)


def normalize_math(text: str) -> str:
    """Undo LaTeX so values can be read: `$x_1 = 2{,}5$` -> `x1 = 2,5`, `\\frac{1}{2}` -> `1/2`."""
    text = normalize_text(text).translate(_SUBSCRIPTS)
    text = (
        text.replace("{,}", ",").replace("\\pm", "±").replace("\\left", "").replace("\\right", "")
    )
    text = _LATEX_FRAC.sub(r"(\1)/(\2)", text)
    text = re.sub(r"\((-?\d+(?:[.,]\d+)?)\)/\((-?\d+(?:[.,]\d+)?)\)", r"\1/\2", text)
    text = _LATEX_SUB.sub(r"x\1", text)
    text = re.sub(r"\\[()\[\]]|\$", " ", text)
    return text


def _math_value(raw: str) -> float | None:
    raw = raw.replace(" ", "")
    negative = raw.startswith("-")
    raw = raw.lstrip("-")
    if "/" in raw:
        top, _, bottom = raw.partition("/")
        bottom_negative = bottom.startswith("-")
        a, b = parse_decimal(top), parse_decimal(bottom.lstrip("-"))
        if a is None or b is None or b == 0:
            return None
        value = a / b
        negative ^= bottom_negative
    else:
        parsed = parse_decimal(raw)
        if parsed is None:
            return None
        value = parsed
    return float(-value if negative else value)


def _add(values: list[float], value: float | None, plus_minus: bool) -> None:
    if value is None:
        return
    for v in (value, -value) if plus_minus else (value,):
        if not any(abs(v - old) < 1e-9 for old in values):
            values.append(v)


def find_math_values(text: str) -> list[float]:
    """Solutions written as `x = 2 atau x = 3`, `x₁ = 2`, `x = ±4`, `x = 1/2`, or `HP = {2, 3}`."""
    text = normalize_math(text)
    values: list[float] = []
    for match in _SOLUTION.finditer(text):
        _add(values, _math_value(match["v"]), bool(match["pm"]))
        position = match.end()
        while more := _MORE.match(text, position):
            _add(values, _math_value(more["v"]), bool(more["pm"]))
            position = more.end()
    for match in _SOLUTION_SET.finditer(text):
        body = match["set"]
        parts = (
            body.split(";")
            if ";" in body
            else re.split(r",\s+", body)
            if ", " in body
            else body.split(",")
        )
        for part in parts:
            if re.fullmatch(rf"\s*{_VALUE}\s*", part):
                _add(values, _math_value(part.strip()), False)
    return values


# --- Report periods -------------------------------------------------------------------------

_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "pertama": 1, "kedua": 2, "ketiga": 3, "keempat": 4}
_PERIOD_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(pattern, re.I), kind)
    for pattern, kind in (
        (r"\b(?:9M|9\s*bulan|sembilan\s+bulan(?:\s+pertama)?|januari\s*[-–]\s*september)\b", "9M"),
        (r"\b(?:1H|H1|semester\s+(?:i|1|pertama)|enam\s+bulan(?:\s+pertama)?"
         r"|januari\s*[-–]\s*juni)\b", "1H"),
        (r"\b(?:kuartal|triwulan|kwartal|quarter)\s*(?:ke-?\s*)?(?P<q>iv|iii|ii|i|[1-4]|pertama"
         r"|kedua|ketiga|keempat)\b", "Q"),
        (r"\bQ(?P<q>[1-4])\b|\b(?P<q2>[1-4])Q\b", "Q"),
        (r"\bjuli\s*[-–]\s*september\b", "Q3"),
        (r"\boktober\s*[-–]\s*desember\b", "Q4"),
        (r"\bapril\s*[-–]\s*juni\b", "Q2"),
        (r"\bjanuari\s*[-–]\s*maret\b", "Q1"),
        (r"\b(?:FY|tahun\s+buku|setahun\s+penuh|sepanjang\s+tahun|tahun\s+penuh)\b", "FY"),
    )
)  # fmt: skip
_GROWTH_PATTERNS = (
    (re.compile(r"(?i)\b(?:QoQ|q-to-q|quarter[- ]on[- ]quarter|dibanding(?:kan)?\s+kuartal"
                r"\s+(?:sebelumnya|lalu|ii|i|iii)\b|secara\s+kuartalan)"), "QoQ"),
    (re.compile(r"(?i)\b(?:YoY|y-o-y|year[- ]on[- ]year|secara\s+tahunan|dibanding(?:kan)?"
                r"\s+(?:periode\s+yang\s+sama\s+)?tahun\s+(?:sebelumnya|lalu))"), "YoY"),
)  # fmt: skip


def parse_period(text: str | None) -> tuple[str | None, str | None]:
    """(base period code, growth basis) from words such as "kuartal III 2026" -> ("Q3-2026",
    None) or "pertumbuhan YoY 9M 2026" -> ("9M-2026", "YoY"). Unknown parts are None."""
    if not text:
        return None, None
    year_match = _YEAR.search(text)
    year = year_match[0] if year_match else None
    head = None
    for pattern, kind in _PERIOD_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue
        if kind == "Q":
            q = (match.groupdict().get("q") or match.groupdict().get("q2") or "").lower()
            head = f"Q{_ROMAN.get(q, q)}"
        else:
            head = kind
        break
    growth = next((kind for pattern, kind in _GROWTH_PATTERNS if pattern.search(text)), None)
    base = f"{head}-{year}" if head and year else None
    return base, growth


@dataclass(frozen=True)
class ParsedPeriod:
    """A report period named in a text: `code` is Q1-Q4, 1H, 2H, 9M or FY."""

    code: str
    year: int | None
    start: int
    end: int
    text: str

    @property
    def label(self) -> str:
        return f"{self.code}-{self.year}" if self.year else self.code


_PERIOD_YEAR = r"(?:,?\s+(?:tahun\s+(?:buku\s+)?)?(?P<y>(?:19|20)\d{2})\b)?"
_CODE_YEAR = r"(?:(?:\s+|-)(?P<y>20\d{2})\b|'?(?P<yy>\d{2})\b|(?![\w]))"
_QUARTER_END = {"maret": 1, "juni": 2, "september": 3, "desember": 4}
_MONTH_RANGES = {
    (1, 3): "Q1", (4, 6): "Q2", (7, 9): "Q3", (10, 12): "Q4",
    (1, 6): "1H", (7, 12): "2H", (1, 9): "9M", (1, 12): "FY",
}  # fmt: skip
_UP_TO_QUARTER = {1: "Q1", 2: "1H", 3: "9M", 4: "FY"}
_NAMED_QUARTER = re.compile(
    r"(?i)\b(?P<upto>(?:hingga|sampai(?:\s+dengan)?|s\.d\.|s/d)\s+(?:akhir\s+)?)?"
    r"(?:kuartal|triwulan|kwartal)\s*(?:ke-?\s*)?"
    rf"(?P<q>iv|iii|ii|i|[1-4]|pertama|kedua|ketiga|keempat)\b{_PERIOD_YEAR}"
)
_CODED_QUARTER = re.compile(rf"\b(?:Q(?P<q>[1-4])|(?P<q2>[1-4])Q){_CODE_YEAR}")
_CODED_SPAN = re.compile(rf"\b(?P<code>9M|1H|H1|6M|2H|H2|FY){_CODE_YEAR}")
_NAMED_SPANS: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(rf"(?i)\b(?:{words})\b{_PERIOD_YEAR}"), code)
    for words, code in (
        (r"(?:sembilan|9)\s+bulan(?:\s+pertama)?(?!\s+(?:yang\s+)?berakhir)", "9M"),
        (r"(?:semester|paruh)\s+(?:i|1|pertama)|(?:enam|6)\s+bulan\s+pertama", "1H"),
        (r"(?:semester|paruh)\s+(?:ii|2|kedua)", "2H"),
        (r"setahun\s+penuh|tahun\s+penuh|sepanjang\s+tahun|tahun\s+buku", "FY"),
    )
)
_MONTHS_ENDED = re.compile(
    r"(?i)\b(?P<n>tiga|enam|sembilan|dua\s+belas|3|6|9|12)\s+bulan\s+(?:yang\s+)?berakhir\s+"
    r"(?:pada\s+)?(?:tanggal\s+)?\d{1,2}\s+(?P<mon>maret|juni|september|desember)"
    r"(?:\s+(?P<y>20\d{2})\b)?"
)
_MONTH_RANGE = re.compile(
    rf"(?i)\b(?P<a>{_MONTH_ALT})\b(?:\s+(?P<y1>20\d{{2}}))?\s*"
    rf"(?:[-–—]|sampai(?:\s+dengan)?|hingga|s\.d\.|s/d)\s*(?P<b>{_MONTH_ALT})\b"
    r"(?:\s+(?P<y>20\d{2})\b)?"
)
_SAME_PERIOD = re.compile(r"^\s*(?:saja|aja)?\s*(?:,\s*(?:yaitu|yakni)\s+|\()\s*$", re.I)


def _year_of(match: re.Match[str]) -> int | None:
    groups = match.groupdict()
    if groups.get("y"):
        return int(groups["y"])
    if groups.get("y1"):
        return int(groups["y1"])
    return 2000 + int(groups["yy"]) if groups.get("yy") else None


def _period_matches(text: str) -> Iterable[tuple[str, re.Match[str]]]:
    for match in _MONTHS_ENDED.finditer(text):
        months = {"tiga": 3, "enam": 6, "sembilan": 9}.get(match["n"].lower())
        months = months or (int(match["n"]) if match["n"].isdigit() else 12)
        quarter = _QUARTER_END[match["mon"].lower()]
        code = f"Q{quarter}" if months == 3 else _UP_TO_QUARTER[quarter]
        if months in (3, quarter * 3):
            yield code, match
    for match in _MONTH_RANGE.finditer(text):
        code = _MONTH_RANGES.get((MONTHS[match["a"].lower()], MONTHS[match["b"].lower()]))
        if code:
            yield code, match
    for match in _NAMED_QUARTER.finditer(text):
        raw = match["q"].lower()
        quarter = _ROMAN.get(raw) or int(raw)
        yield (_UP_TO_QUARTER[quarter] if match["upto"] else f"Q{quarter}"), match
    for match in _CODED_QUARTER.finditer(text):
        yield f"Q{match['q'] or match['q2']}", match
    for match in _CODED_SPAN.finditer(text):
        yield {"H1": "1H", "6M": "1H", "H2": "2H"}.get(match["code"], match["code"]), match
    for pattern, code in _NAMED_SPANS:
        for match in pattern.finditer(text):
            yield code, match


def find_periods(text: str) -> list[ParsedPeriod]:
    """Every report period named in the text, in order: "kuartal III 2026", "9M26", "Juli sampai
    September 2026", "tiga bulan yang berakhir 30 September 2026".

    Months in brackets explain the words before them, so "triwulan II 2026 (Januari–Juni)" is one
    mention, of the half year. "Hingga triwulan III" counts from January.
    """
    text = normalize_text(text)
    found: list[ParsedPeriod] = []
    taken: list[Span] = []
    for code, match in _period_matches(text):
        if not _overlaps(match.span(), taken):
            taken.append(match.span())
            found.append(ParsedPeriod(code, _year_of(match), *match.span(), match[0]))
    merged: list[ParsedPeriod] = []
    for period in sorted(found, key=lambda p: p.start):
        before = merged[-1] if merged else None
        if before and _SAME_PERIOD.match(text[before.end : period.start]):
            code = before.code if period.code == before.code else period.code
            span = (before.start, period.end)
            merged[-1] = ParsedPeriod(code, period.year or before.year, *span, text[slice(*span)])
        else:
            merged.append(period)
    return merged


# --- Named sources --------------------------------------------------------------------------

_CITE_BEFORE = re.compile(
    r"(?i:\b(?:menurut|berdasarkan|sumber(?:nya)?|data|rilis|laporan|publikasi|dikutip\s+dari"
    r"|dari\s+situs|situs\s+resmi|laman\s+resmi|merujuk|mengacu|dirilis\s+oleh|diterbitkan"
    r"\s+oleh|cek|lihat|kunjungi)\b[^.\n]{0,25})$"
)
_CITE_AFTER = re.compile(
    r"(?i:^[^.\n]{0,15}\b(?:mencatat|melaporkan|merilis|menyebutkan|mengumumkan|menyatakan"
    r"|mempublikasikan))"
)


def find_named_sources(text: str, publishers: dict[str, list[str]]) -> list[str]:
    """Canonical names of official publishers cited in the text ("menurut BPS", "BPS mencatat").

    A bare mention is not a citation: the name needs a citing word before it or a reporting
    verb after it, in the same sentence.
    """
    found: list[str] = []
    for canonical, aliases in publishers.items():
        for alias in sorted(aliases, key=len, reverse=True):
            pattern = re.compile(rf"(?<![\w]){re.escape(alias)}(?![\w])")
            for match in pattern.finditer(text):
                before = text[max(0, match.start() - 60) : match.start()]
                after = text[match.end() : match.end() + 40]
                if _CITE_BEFORE.search(before) or _CITE_AFTER.search(after):
                    if canonical not in found:
                        found.append(canonical)
                    break
            if canonical in found:
                break
    return found
