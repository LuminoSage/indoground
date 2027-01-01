"""Calculator and period guard (SPEC 11 step 4).

Company reports give totals since January. When a question asks for one quarter, the quarter is
the difference between two such totals. The calculator reads the totals from the passages, does
the subtraction and the growth rate, and hands the working to the model. After the model has
answered, the guard checks that the answer is about the period that was asked.

Reading is deliberately strict. A figure counts only when the words between the measure and the
amount leave no doubt that it is the company's own total for a named period. "Pendapatan bunga"
or a segment's revenue is skipped, and so is a period with two different totals. Then there is no
calculation, and the model answers from the passages alone.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from indoground.format_id import decimal_text, period_name
from indoground.layer.formatter import latex_to_text
from indoground.layer.passages import Passage
from indoground.layer.sentences import split_sentences
from indoground.parse_id import ParsedPeriod, find_numbers, find_periods, normalize_text

PeriodKey = tuple[str, int]  # ("Q3", 2026)

_METRICS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (name, re.compile(rf"(?i)\b(?:{words})(?:nya)?\b"))
    for name, words in (
        ("pendapatan", r"(?:pendapatan|penjualan)(?:\s+(?:bersih|konsolidasi(?:an)?))*"),
        ("laba bersih", r"laba\s+bersih(?:\s+konsolidasi(?:an)?)?|keuntungan\s+bersih"),
        ("laba usaha", r"laba\s+(?:usaha|operasi(?:onal)?)"),
        ("EBITDA", r"ebitda"),
    )
)
# Words that may stand between a measure and its amount without changing what is measured.
_NEUTRAL = frozenset(
    "bersih konsolidasi konsolidasian perseroan perusahaan grup group entitas anak dan yang"
    " sebesar senilai mencapai tercatat tercatatnya menjadi adalah sekitar ini pada untuk di"
    " selama sepanjang periode dalam mencatat mencatatkan membukukan melaporkan meraih meraup"
    " tumbuh naik meningkat turun menurun yoy qoq secara tahunan kuartalan persen pt tbk persero"
    " fiktif hingga sampai per dari dibandingkan dibanding tahun lalu sebelumnya sama"
    " sementara sedangkan adapun yaitu yakni itu tersebut".split()
)
_LEGAL = frozenset("pt tbk persero fiktif".split())
_NOT_INITIALS = frozenset("pt tbk persero dan".split())
_COMPANY_FILLER = frozenset("bank indonesia group grup".split())
_LISTED_COMPANY = re.compile(r"(?i)\bPT\s+([^,;:()]+?)\s+(?:\(Persero\)\s+)?Tbk\b")
# Capitalised words that can stand next to a company's name without being part of it.
_REPORT_WORDS = frozenset(
    "berapa pendapatan penjualan laba rugi ebitda kuartal triwulan semester tahun q1 q2 q3 q4 1h 9m"
    " fy di pada untuk dari dan bersih apakah kalau naik turun januari april juli oktober".split()
)
_FOLLOWS = re.compile(
    r"(?i)^\s*(?:pada|untuk|di|selama|sepanjang|dalam|per)?\s*(?:periode\s+)?$"
)  # "Rp5 triliun pada <period>"
_SAME_PERIOD = re.compile(
    r"(?i)\b(?:periode|kuartal|triwulan|semester)\s+yang\s+sama\s+(?:pada\s+|di\s+)?"
    r"(?:tahun\s+)?(?:(?P<y>20\d{2})\b|(?:lalu|sebelumnya)\b)"
)
_BASE_AMOUNT = re.compile(r"(?i)\b(?:dari|dibanding(?:kan)?|versus|vs\.?)\s*$")
_NEGATED = re.compile(r"(?i),?\s*\bbukan(?:nya)?\s+[^,.?!]*")
_ASKS_GROWTH = re.compile(
    r"(?i)\b(?:persen|persentase|yoy|qoq)\b|%|\b(?:naik|turun|tumbuh)(?:nya)?\s+berapa\b"
)
_YEAR_AGO = re.compile(
    r"(?i)\byoy\b|\by-o-y\b|\byear[- ]on[- ]year\b|\btahun\s+(?:lalu|sebelumnya|kemarin)\b"
    r"|\bsecara\s+tahunan\b|\byang\s+sama\b"
)
_QUARTER_AGO = re.compile(
    r"(?i)\bqoq\b|\bq-to-q\b|\bsecara\s+kuartalan\b"
    r"|\b(?:kuartal|triwulan)\s+(?:lalu|sebelumnya|kemarin)\b"
)
_LAST_QUARTER = {"Q1": 1, "Q2": 2, "1H": 2, "Q3": 3, "9M": 3, "Q4": 4, "2H": 4, "FY": 4}
# A quarter as the difference of two totals since January.
_PARTS = {"Q2": ("1H", "Q1"), "Q3": ("9M", "1H"), "Q4": ("FY", "9M")}
_THREE_MONTHS = re.compile(r"(?i)\b(?:tiga|3)\s+bulan\b|\b(?:april|juli|oktober)\b")
_SCALES = {"miliar": Decimal(10**9), "triliun": Decimal(10**12), "juta": Decimal(10**6)}
SAME_VALUE = Decimal("0.005")  # half a percent: rounding between two reports
QUARTER_SLACK = Decimal("0.02")  # a stated quarter against the difference of two rounded totals
GROWTH_SLACK = 0.15  # percentage points


# --- What the question asks -----------------------------------------------------------------


@dataclass(frozen=True)
class PeriodRequest:
    metric: str
    period: PeriodKey
    base: PeriodKey | None = None  # set when the question asks for a change
    growth: bool = False

    @property
    def name(self) -> str:
        return period_name(*self.period)


def _metric_of(text: str) -> str | None:
    found = [(m.start(), name) for name, pattern in _METRICS for m in pattern.finditer(text)]
    return min(found)[1] if found else None


def _year_before(period: PeriodKey) -> PeriodKey:
    return period[0], period[1] - 1


def _quarter_before(period: PeriodKey) -> PeriodKey | None:
    code, year = period
    if not code.startswith("Q"):
        return None
    number = int(code[1])
    return (f"Q{number - 1}", year) if number > 1 else ("Q4", year - 1)


def read_request(
    question: str,
    periods_in: Callable[[str], list[ParsedPeriod]] = find_periods,
    metric_of: Callable[[str], str | None] = _metric_of,
) -> PeriodRequest | None:
    """The measure and period asked for, and the period to compare with. None when either is
    missing: "bukan yang sembilan bulan" names a period the user does not want."""
    text = _NEGATED.sub(" ", normalize_text(question))
    metric = metric_of(text)
    named = periods_in(text)
    years = [p.year for p in named if p.year]
    if metric is None or not named or not years:
        return None
    periods = list(dict.fromkeys((p.code, p.year or years[0]) for p in named))
    # Several periods: the latest is asked about, the earlier one is the comparison.
    periods.sort(key=lambda p: (p[1], _LAST_QUARTER[p[0]]), reverse=True)
    growth = bool(_ASKS_GROWTH.search(text))
    if not growth:
        return PeriodRequest(metric, periods[0])
    base: PeriodKey | None = None
    if len(periods) > 1:
        base = periods[1]
    elif _QUARTER_AGO.search(text):
        base = _quarter_before(periods[0])
    elif _YEAR_AGO.search(text):
        base = _year_before(periods[0])
    return PeriodRequest(metric, periods[0], base, growth=True)


def needed_periods(request: PeriodRequest) -> list[PeriodKey]:
    """The periods whose totals answer the question: the one asked for, the one it is compared
    with, and the totals since January that give a quarter by subtraction."""
    asked = [p for p in (request.period, request.base) if p]
    parts = [[p, *((part, p[1]) for part in _PARTS.get(p[0], ()))] for p in asked]
    return list(dict.fromkeys(period for group in parts for period in group))


# --- What the passages say ------------------------------------------------------------------


@dataclass(frozen=True)
class Figure:
    metric: str
    period: PeriodKey
    value: Decimal
    scale: str  # the word it was written with: miliar, triliun
    source: int  # passage number
    three_months: bool = False  # the source spells out that it covers three months only


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def _initials(company: str) -> str:
    names = [w for w in re.findall(r"[A-Za-z]+", company) if w.lower() not in _NOT_INITIALS]
    return "".join(word[0] for word in names).lower()


def company_of(passage: Passage) -> str:
    """The company a passage is about: a "PT ... Tbk" in its title, else its publisher. A report
    can be published by someone else."""
    named = _LISTED_COMPANY.search(passage.title)
    company = named[1] if named else passage.publisher
    return " ".join(w for w in re.findall(r"[a-z0-9]+", company.lower()) if w not in _LEGAL)


def company_words(passage: Passage) -> set[str]:
    """The words of the company's name and its initials: "BCA" is Bank Central Asia."""
    name = company_of(passage)
    return _words(name) | {_initials(name)}


def company_match(question: str, company: str) -> int:
    """How many words of the company's name the question uses; "BCA" counts for Bank Central Asia.
    Zero when the name goes on differently: "Maju Sentosa" is not Maju Jaya."""
    names = _words(company)
    initials = _initials(company)
    own = names | ({initials} if len(initials) >= 3 else set())
    tokens = list(re.finditer(r"[A-Za-z0-9]+", question))
    score = 0
    for at, token in enumerate(tokens):
        if token[0].lower() not in own - _COMPANY_FILLER:
            continue
        score += 1
        for other in tokens[max(0, at - 1) : at] + tokens[at + 1 : at + 2]:
            left, right = sorted((token, other), key=lambda t: t.start())
            word = other[0].lower()
            if (
                question[left.end() : right.start()].isspace()
                and other[0][0].isupper()
                and word not in own | _LEGAL | _COMPANY_FILLER | _REPORT_WORDS
            ):
                return 0
    return score


def _periods_in(sentence: str) -> list[ParsedPeriod]:
    """Named periods, plus "periode yang sama 2025", which repeats the one before it."""
    named = [p for p in find_periods(sentence) if p.year]
    found = list(named)
    for match in _SAME_PERIOD.finditer(sentence):
        earlier = [p for p in named if p.end <= match.start()]
        if earlier:
            last = earlier[-1]
            assert last.year is not None
            year = int(match["y"]) if match["y"] else last.year - 1
            found.append(ParsedPeriod(last.code, year, *match.span(), match[0]))
    return sorted(found, key=lambda p: p.start)


def _period_for(
    sentence: str, start: int, end: int, periods: list[ParsedPeriod]
) -> ParsedPeriod | None:
    """The period of the amount at [start, end): one that follows it directly ("Rp5 triliun pada
    semester I"), else the nearest before it, else the first after it."""
    after = [p for p in periods if p.start >= end]
    if after and _FOLLOWS.match(sentence[end : after[0].start]):
        return after[0]
    if _BASE_AMOUNT.search(sentence[:start]):
        return None  # "naik 24% dari Rp13 triliun": a comparison with a period left unsaid
    before = [p for p in periods if p.end <= start]
    return before[-1] if before else (after[0] if after else None)


def _is_total(between: str, company: set[str]) -> bool:
    words = re.findall(r"[^\W\d_]+", between.lower())
    return all(word in _NEUTRAL or word in company for word in words)


def _blank(text: str, spans: Iterable[tuple[int, int]]) -> str:
    for start, end in spans:
        text = text[:start] + " " * (end - start) + text[end:]
    return text


def read_figures(passage: Passage) -> list[Figure]:
    company = company_words(passage)
    figures = []
    for sentence in split_sentences(normalize_text(passage.text)):
        text = sentence.text
        periods = _periods_in(text)
        numbers = find_numbers(text, [(p.start, p.end) for p in periods])
        spans = [(p.start, p.end) for p in periods] + [(n.start, n.end) for n in numbers]
        measures = sorted(
            (m.start(), m.end(), name) for name, pattern in _METRICS for m in pattern.finditer(text)
        )
        for number in numbers:
            scale = re.search(r"(?i)miliar|milyar|triliun|trilyun|juta", number.text)
            if number.unit != "IDR" or scale is None or number.value <= 0:
                continue
            before = [m for m in measures if m[1] <= number.start]
            if not before:
                continue
            _, end, metric = before[-1]
            if not _is_total(_blank(text, spans)[end : number.start], company):
                continue
            period = _period_for(text, number.start, number.end, periods)
            if period is None or period.year is None:
                continue
            word = scale[0].lower().replace("milyar", "miliar").replace("trilyun", "triliun")
            value = Decimal(repr(number.value)).quantize(Decimal(1), ROUND_HALF_UP)
            key = (period.code, period.year)
            exact = bool(_THREE_MONTHS.search(period.text))
            figures.append(Figure(metric, key, value, word, passage.number, exact))
    return figures


def _close(a: Decimal, b: Decimal) -> bool:
    return abs(a - b) <= SAME_VALUE * max(abs(a), abs(b))


def _digits(value: Decimal) -> int:
    return len(str(value).rstrip("0"))


def totals(figures: Iterable[Figure], metric: str) -> dict[PeriodKey, Figure]:
    """One figure per period. Two that differ by more than rounding cancel each other; of two
    that agree, the more exact one stays."""
    best: dict[PeriodKey, Figure] = {}
    unclear: set[PeriodKey] = set()
    for figure in figures:
        if figure.metric != metric:
            continue
        known = best.get(figure.period)
        if known is None:
            best[figure.period] = figure
        elif not _close(known.value, figure.value):
            unclear.add(figure.period)
        elif _digits(figure.value) > _digits(known.value):
            best[figure.period] = figure
    return {period: figure for period, figure in best.items() if period not in unclear}


# --- The calculation ------------------------------------------------------------------------


@dataclass(frozen=True)
class Amount:
    period: PeriodKey
    value: Decimal
    scale: str
    sources: tuple[int, ...]
    parts: tuple[Figure, Figure] | None = None  # total and earlier total, when subtracted

    @property
    def text(self) -> str:
        return amount_text(self.value, self.scale)


@dataclass(frozen=True)
class Calculation:
    request: PeriodRequest
    lines: tuple[str, ...]
    result: Decimal  # rupiah, or percent for a change
    unit: Literal["IDR", "percent"]
    result_text: str
    sources: tuple[int, ...]


def amount_text(value: Decimal, scale: str) -> str:
    scaled = value / _SCALES[scale]
    return f"Rp{decimal_text(scaled, 6)} {scale}"


def _marks(sources: Iterable[int]) -> str:
    return "".join(f"[{n}]" for n in dict.fromkeys(sources))


def _is_one_quarter(figure: Figure, total: Figure | None, earlier: Figure | None) -> bool:
    """Whether a figure given for the second, third or fourth quarter covers that quarter alone.

    Press releases write "menutup kuartal III, pendapatan Rp113 triliun" and mean the nine months.
    So the figure must say "tiga bulan", or fit the totals since January."""
    if total and earlier:
        return abs(figure.value - (total.value - earlier.value)) <= QUARTER_SLACK * figure.value
    if figure.three_months:
        return True
    number = int(figure.period[0][1])
    if total:  # near a share of 1/n of it, and not near all of it
        return figure.value < total.value * (number + 1) / (2 * number)
    if earlier:
        return figure.value < earlier.value * (number + 1) / (2 * (number - 1))
    return False


def _amount(known: dict[PeriodKey, Figure], period: PeriodKey) -> Amount | None:
    code, year = period
    direct = known.get(period)
    total, earlier = (known.get((part, year)) for part in _PARTS.get(code, ("", "")))
    if direct is not None:
        if code in _PARTS and not _is_one_quarter(direct, total, earlier):
            return None
        return Amount(period, direct.value, direct.scale, (direct.source,))
    if total is None or earlier is None or total.value <= earlier.value:
        return None
    scale = min(total.scale, earlier.scale, key=lambda s: _SCALES[s])
    sources = tuple(dict.fromkeys((total.source, earlier.source)))
    return Amount(period, total.value - earlier.value, scale, sources, (total, earlier))


def _working(metric: str, amount: Amount) -> str:
    name = f"{metric[0].upper()}{metric[1:]} {period_name(*amount.period)}"
    if amount.parts is None:
        return f"{name} = {amount.text} (tertulis di sumber) {_marks(amount.sources)}"
    total, earlier = amount.parts
    return (
        f"{name} = {period_name(*total.period)} − {period_name(*earlier.period)}"
        f" = {amount_text(total.value, total.scale)} − {amount_text(earlier.value, earlier.scale)}"
        f" = {amount.text} {_marks(amount.sources)}"
    )


def own_passages(question: str, passages: Sequence[Passage]) -> list[Passage]:
    """The passages of one company only: the one whose name fits the question best."""
    matches = {name: company_match(question, name) for name in map(company_of, passages)}
    best = max(matches.values(), default=0)
    names = [name for name, score in matches.items() if score == best]
    if best == 0 or len(names) != 1:
        return []
    return [p for p in passages if company_of(p) == names[0]]


def calculate(
    question: str, passages: Sequence[Passage], request: PeriodRequest | None = None
) -> Calculation | None:
    """The answer worked out from the passages, or None when they do not settle it."""
    request = request or read_request(question)
    if request is None:
        return None
    own = own_passages(question, passages)
    known = totals((f for p in own for f in read_figures(p)), request.metric)
    amount = _amount(known, request.period)
    if amount is None:
        return None
    lines = [_working(request.metric, amount)]
    if not request.growth:
        return Calculation(request, tuple(lines), amount.value, "IDR", amount.text, amount.sources)
    base = _amount(known, request.base) if request.base else None
    if base is None or base.value <= 0:
        return None
    lines.append(_working(request.metric, base))
    change = (amount.value - base.value) / base.value * 100
    word = "naik" if change > 0 else "turun" if change < 0 else "tetap,"
    result = f"{word} {decimal_text(abs(change))}%"
    sources = tuple(dict.fromkeys((*amount.sources, *base.sources)))
    lines.append(
        f"Perubahan {request.name} dibanding {period_name(*base.period)}"
        f" = ({amount.text} − {base.text}) / {base.text} × 100% = {result} {_marks(sources)}"
    )
    return Calculation(request, tuple(lines), change, "percent", result, sources)


# --- The guard ------------------------------------------------------------------------------


def _states(answer: str, calculation: Calculation) -> bool:
    target = float(calculation.result)
    values = [n.value for n in find_numbers(answer) if n.unit == calculation.unit]
    if calculation.unit == "percent":
        # "turun 3,7%" may be read with or without its sign.
        return any(abs(abs(v) - abs(target)) <= GROWTH_SLACK for v in values)
    return any(abs(v - target) <= float(SAME_VALUE) * abs(target) for v in values)


def check_period(
    answer: str, request: PeriodRequest | None, calculation: Calculation | None
) -> list[str]:
    """What is wrong with the period of an answer, in words the model can act on."""
    if request is None:
        return []
    answer = latex_to_text(answer)
    if calculation is not None:
        if _states(answer, calculation):
            return []
        return [
            f"Jawaban tidak memuat hasil hitungan untuk {request.name}: {calculation.result_text}."
        ]
    stated = {(p.code, p.year) for p in find_periods(answer) if p.year}
    if stated and request.period not in stated:
        return [f"Pertanyaan meminta {request.name}, tetapi jawaban memakai periode lain."]
    return []
