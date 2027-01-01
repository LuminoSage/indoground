"""Work out a period from any stated figures, or show that they do not settle it (layer 0.3).

Layer 0.2 knew three sums: a quarter is the difference of two totals since January. Here every
stated period is a row of four quarters, and the period asked for is a sum of such rows: nine months
minus the third quarter is the first half, a full year minus nine months is the fourth quarter.

There are three outcomes. A `Calculation`; a `Gap`, when every figure of the report was read and
they leave the answer open; or None, when something was not clear and nothing can be said.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from itertools import combinations, product

from indoground.format_id import decimal_text, period_name
from indoground.layer.passages import Passage
from indoground.layer.period import (
    Calculation,
    PeriodKey,
    PeriodRequest,
    amount_text,
    own_passages,
    read_request,
)
from indoground.layer.report_periods import find_report_periods
from indoground.layer.reports import Reading, Stated, measure_of, mentions, read_report
from indoground.parse_id import find_numbers, normalize_text

QUARTERS = {
    "Q1": (1, 0, 0, 0), "Q2": (0, 1, 0, 0), "Q3": (0, 0, 1, 0), "Q4": (0, 0, 0, 1),
    "1H": (1, 1, 0, 0), "2H": (0, 0, 1, 1), "9M": (1, 1, 1, 0), "FY": (1, 1, 1, 1),
}  # fmt: skip
_SINCE_JANUARY = {1: "Q1", 2: "1H", 3: "9M", 4: "FY"}
_POWER = {"juta": 6, "miliar": 9, "triliun": 12}
MAX_TERMS = 4  # the fourth quarter as a year minus three quarters
NEAR = Decimal("0.005")


@dataclass(frozen=True)
class Term:
    sign: int
    figure: Stated


@dataclass(frozen=True)
class Derived:
    period: PeriodKey
    value: Decimal
    terms: tuple[Term, ...]

    @property
    def step(self) -> Decimal:
        return sum((t.figure.step for t in self.terms), Decimal(0))

    @property
    def scale(self) -> str:
        return min((t.figure.scale for t in self.terms), key=_POWER.__getitem__)

    @property
    def text(self) -> str:
        return amount_text(self.value, self.scale)

    @property
    def sources(self) -> tuple[int, ...]:
        return tuple(dict.fromkeys(t.figure.source for t in self.terms))


@dataclass(frozen=True)
class Gap:
    """The report was read, and it does not give what was asked."""

    request: PeriodRequest
    lines: tuple[str, ...]
    values: tuple[Decimal, ...]  # what an answer may still repeat
    sources: tuple[int, ...]


@dataclass
class Known:
    """One figure per period of one measure."""

    figures: dict[PeriodKey, Stated] = field(default_factory=dict)
    doubtful: set[PeriodKey] = field(default_factory=set)


def _agree(a: Decimal, b: Decimal, slack: Decimal) -> bool:
    return abs(a - b) <= slack


def known_figures(figures: Iterable[Stated], metric: str) -> Known:
    """The most exact figure of each period. Two that cannot be roundings of each other make the
    period doubtful, and so does a "kuartal III" that turns out to be the nine months."""
    known = Known()
    for figure in figures:
        if figure.metric != metric or figure.period in known.doubtful:
            continue
        there = known.figures.get(figure.period)
        if there and not _agree(there.value, figure.value, max(there.step, figure.step)):
            known.doubtful.add(figure.period)
            del known.figures[figure.period]
        elif there is None or figure.step < there.step:
            known.figures[figure.period] = figure
    for period, figure in list(known.figures.items()):
        if _SINCE_JANUARY.get(int(period[0][1]) if period[0][0] == "Q" else 0) in (None, "Q1"):
            continue  # a total, or the first quarter, which is both
        if not figure.three_months and not _covers_one_quarter(figure, known.figures):
            del known.figures[period]
            total = known.figures.get((_SINCE_JANUARY[int(period[0][1])], period[1]))
            # A nine-month total under the name of a quarter. Otherwise it stays a doubt.
            if total is None or not _agree(
                total.value, figure.value, max(total.step, figure.step, NEAR * total.value)
            ):
                known.doubtful.add(period)
    return known


def _covers_one_quarter(figure: Stated, figures: dict[PeriodKey, Stated]) -> bool:
    """Press releases write "menutup kuartal III, pendapatan Rp113 triliun" and mean nine months.
    Without the words "tiga bulan", the size has to fit the totals since January."""
    number, year = int(figure.period[0][1]), figure.period[1]
    total = figures.get((_SINCE_JANUARY[number], year))
    earlier = figures.get((_SINCE_JANUARY[number - 1], year))
    if total and earlier:
        steps = figure.step + total.step + earlier.step
        return _agree(figure.value, total.value - earlier.value, steps)
    if total:  # near a share of 1/n of it, and not near all of it
        return figure.value < total.value * (number + 1) / (2 * number)
    if earlier:
        return figure.value < earlier.value * (number + 1) / (2 * (number - 1))
    return False


def derive(known: Known, period: PeriodKey) -> Derived | None:
    """The period as a sum of stated ones: the shortest sum, of the most exact figures. None when
    there is none, or when two ways disagree by more than rounding."""
    if period in known.doubtful:
        return None
    target = QUARTERS[period[0]]
    same_year = [f for (_, year), f in sorted(known.figures.items()) if year == period[1]]
    ways: list[Derived] = []
    for count in range(1, MAX_TERMS + 1):
        for chosen in combinations(same_year, count):
            rows = [QUARTERS[f.period[0]] for f in chosen]
            for signs in product((1, -1), repeat=count):
                total = tuple(
                    sum(s * row[q] for s, row in zip(signs, rows, strict=True)) for q in range(4)
                )
                if total != target:
                    continue
                value = sum((s * f.value for s, f in zip(signs, chosen, strict=True)), Decimal(0))
                terms = [Term(s, f) for s, f in zip(signs, chosen, strict=True)]
                terms.sort(key=lambda t: (-t.sign, -t.figure.value))
                ways.append(Derived(period, value, tuple(terms)))
    if not ways:
        return None
    best = min(ways, key=lambda w: (len(w.terms), w.step))
    if best.value <= 0 or not all(_agree(best.value, w.value, best.step + w.step) for w in ways):
        return None
    return best


# --- The working, in words ------------------------------------------------------------------


def _marks(sources: Iterable[int]) -> str:
    return "".join(f"[{n}]" for n in dict.fromkeys(sources))


def _capital(text: str) -> str:
    return f"{text[0].upper()}{text[1:]}"


def _working(metric: str, amount: Derived) -> str:
    name = f"{_capital(metric)} {period_name(*amount.period)}"
    if len(amount.terms) == 1:
        return f"{name} = {amount.text} (tertulis di sumber) {_marks(amount.sources)}"

    def joined(parts: Sequence[str]) -> str:
        signs = ["" if t.sign > 0 else "− " for t in amount.terms]
        signs = [signs[0], *(s or "+ " for s in signs[1:])]
        return " ".join(f"{sign}{part}" for sign, part in zip(signs, parts, strict=True))

    periods = joined([period_name(*t.figure.period) for t in amount.terms])
    values = joined([amount_text(t.figure.value, t.figure.scale) for t in amount.terms])
    return f"{name} = {periods} = {values} = {amount.text} {_marks(amount.sources)}"


def _solved(request: PeriodRequest, known: Known) -> Calculation | None:
    amount = derive(known, request.period)
    if amount is None:
        return None
    lines = [_working(request.metric, amount)]
    if not request.growth:
        return Calculation(request, tuple(lines), amount.value, "IDR", amount.text, amount.sources)
    base = derive(known, request.base) if request.base else None
    if base is None:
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


def asked_for(request: PeriodRequest) -> str:
    """The figure of the question in words: "pendapatan kuartal III 2026"."""
    if request.growth and request.base:
        return f"perubahan {request.metric} {request.name} dibanding {period_name(*request.base)}"
    return f"{request.metric} {request.name}"


def _gap(request: PeriodRequest, known: Known, own: Sequence[Passage]) -> Gap:
    rows = sorted(known.figures.values(), key=lambda f: (f.period[1], f.period[0]), reverse=True)
    if not rows:
        line = f"{_capital(request.metric)} perusahaan ini tidak disebut di sumber yang tersedia."
        return Gap(request, (line,), (), tuple(p.number for p in own))
    listed = "; ".join(
        f"{period_name(*f.period)} {amount_text(f.value, f.scale)} {_marks([f.source])}"
        for f in rows
    )
    lines = (
        f"{_capital(request.metric)} yang tertulis di sumber: {listed}",
        f"Angka itu tidak cukup untuk menghitung {asked_for(request)}.",
    )
    return Gap(
        request,
        lines,
        tuple(f.value for f in rows),
        tuple(dict.fromkeys(f.source for f in rows)),
    )


def _gives_percentages(passages: Sequence[Passage]) -> bool:
    """A change in percent may be the answer itself, or the way to it."""
    return any(n.unit == "percent" for p in passages for n in find_numbers(p.text))


def read_report_request(question: str) -> PeriodRequest | None:
    return read_request(question, find_report_periods, measure_of)


def work_out(
    question: str,
    passages: Sequence[Passage],
    request: PeriodRequest,
    more: Sequence[Stated] = (),
) -> Calculation | Gap | None:
    """The answer from the reports of the company in the question. `more` holds figures that were
    read in another way."""
    own = own_passages(question, passages)
    if not own:
        return None
    readings: list[Reading] = [read_report(p) for p in own]
    known = known_figures([*(f for r in readings for f in r.figures), *more], request.metric)
    solved = _solved(request, known)
    if solved is not None:
        return solved
    asked = [p for p in (request.period, request.base) if p]
    if (
        known.doubtful
        or (request.growth and request.base is None)
        or not all(r.complete_for(request.metric) for r in readings)
        or _gives_percentages(own)
        or any(derive(known, p) is None and p in known.figures for p in asked)
    ):
        return None
    if not known.figures and any(mentions(normalize_text(p.text), request.metric) for p in own):
        return None
    return _gap(request, known, own)
