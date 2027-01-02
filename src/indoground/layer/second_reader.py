"""The model as a second reader of a report (layer 0.3, SPEC 11 step 4).

Code reads the usual styles of report; there are always others. Where code cannot settle a
question, the model is asked to copy the figures, one per line, each with a word-for-word quote.
It is never asked to calculate. A line counts only when code can prove it: the quote is in the
report, it holds the amount, it speaks of the measure, and no period in it contradicts the one the
model names. The sum is then done by code, like always.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from indoground.layer.passages import Passage
from indoground.layer.report_periods import dated_periods, find_report_periods
from indoground.layer.reports import (
    Amount,
    Stated,
    amounts_in,
    heading_unit,
    is_difference,
    is_part,
    measures_in,
    only_year,
    read_report,
    says_three_months,
)
from indoground.parse_id import ParsedPeriod, normalize_text

PROMPT = Path(__file__).parent.parent / "prompts" / "reader.txt"
READER_TOKENS = 500
MAX_LINES = 24
BEFORE, AFTER = 400, 60  # characters around a quote that are looked at too
MAX_QUOTE = 120  # words and signs
_AMOUNT_WORDS = frozenset("rp rupiah idr ribu ribuan juta jutaan miliar miliaran triliun".split())
_SENTENCE_END = re.compile(r"\n|[.!?]\s")


@dataclass(frozen=True)
class Copied:
    """What the second reading gave. `refused` says why lines did not count."""

    figures: tuple[Stated, ...]
    refused: tuple[str, ...]


@cache
def _instructions() -> str:
    return PROMPT.read_text(encoding="utf-8").strip()


def reader_messages(metric: str, passages: Sequence[Passage]) -> list[dict[str, str]]:
    report = "\n\n".join(f"{p.title}\n{p.text}" for p in passages)
    return [{"role": "user", "content": _instructions().format(metric=metric, report=report)}]


@dataclass(frozen=True)
class _Place:
    """A quote where it stands in the report."""

    passage: Passage
    quote: str
    before: str  # what the report says right before it
    after: str

    @property
    def sentence_before(self) -> str:
        return _SENTENCE_END.split(self.before)[-1]


def _find(quote: str, passages: Sequence[Passage]) -> _Place | None:
    """Word for word; only blanks, quotation marks and Markdown may differ."""
    tokens = re.findall(r"\w+|[^\w\s]", normalize_text(quote).strip(" .…|-•"))
    tokens = [t for t in tokens if t not in '*_"“”`|']
    words = [t for t in tokens if t.isalpha() and t.lower() not in _AMOUNT_WORDS]
    if not any(len(w) >= 3 for w in words) or len(tokens) > MAX_QUOTE:
        return None
    pattern = re.compile(r"[\s*_\"“”`|]*".join(map(re.escape, tokens)), re.I)
    for passage in passages:
        text = normalize_text(passage.text)
        found = pattern.search(text)
        if found:
            before = text[max(0, found.start() - BEFORE) : found.start()]
            after = _SENTENCE_END.split(text[found.end() : found.end() + AFTER])[0]
            return _Place(passage, found[0], before, after)
    return None


def _measured(place: _Place, amount: Amount) -> str | None:
    """The measure that the quoted words give the amount."""
    inside = measures_in(place.quote)
    before = [m for m in inside if m[1] <= amount.number.start]
    found = before or inside or measures_in(place.before)
    if not found:
        return None
    return found[-1][2] if before or not inside else found[0][2]


def _fits(place: _Place, amounts: Sequence[Amount], at: int, period: tuple[str, int]) -> bool:
    """Whether the report gives this amount this period, or leaves room for it."""
    year = only_year(place.passage)

    def keys(periods: Sequence[ParsedPeriod]) -> list[tuple[str, int | None]]:
        return [(p.code, p.year) for p in periods]

    inside = keys(dated_periods(place.quote, year))
    if inside:
        return period in inside
    # The period stands above: on the nearest line that names one, one per column.
    for line in reversed(place.before.splitlines()):
        above = keys(dated_periods(line, year))
        if above:
            return len(above) == len(amounts) and above[at] == period
    return False


def _proven(line: str, metric: str, passages: Sequence[Passage]) -> Stated | str:
    """The figure of one line, or the reason why it does not count."""
    parts = [part.strip() for part in line.strip(" |-•*").split("|", 2)]
    if len(parts) != 3:
        return "form"
    named = [p for p in find_report_periods(parts[0]) if p.year]
    if len(named) != 1 or named[0].year is None:
        return "period"
    period = (named[0].code, named[0].year)
    place = _find(parts[2], passages)
    if place is None:
        return "quote"
    unit = heading_unit(normalize_text(place.passage.text))
    said, there = amounts_in(parts[1], unit), amounts_in(place.quote, unit)
    at = [n for n, a in enumerate(there) if said and a.value == said[0].value]
    if len(said) != 1 or len(at) != 1:
        return "amount"
    amount = there[at[0]]
    if _measured(place, amount) != metric:
        return "measure"
    around = f"{place.sentence_before} {place.quote}"
    if is_part(around) or is_part(place.after, start_only=True):
        return "part"
    if is_difference(place.quote, amount):
        return "difference"
    if not _fits(place, there, at[0], period):
        return "period"
    # Where code reads the same amount, it has the last word about the period.
    read = {f.period for f in read_report(place.passage).figures if f.value == amount.value}
    if read and period not in read:
        return "period"
    return Stated(
        metric=metric,
        period=period,
        value=amount.value,
        scale=amount.scale,
        source=place.passage.number,
        three_months=says_three_months(place.quote, period),
        step=amount.step,
    )


def read_copied(reply: str, metric: str, passages: Sequence[Passage]) -> Copied:
    figures: list[Stated] = []
    refused: list[str] = []
    for line in [raw for raw in reply.splitlines() if raw.count("|") >= 2][:MAX_LINES]:
        result = _proven(line, metric, passages)
        if isinstance(result, str):
            refused.append(result)
        elif result not in figures:
            figures.append(result)
    return Copied(tuple(figures), tuple(refused))
