"""Where the sources state a figure (layer 0.2, SPEC 11 step 6).

The first layer compared a figure with the cited passages only, digit by digit. In the full runs
that sent right answers back for four reasons, and each has a rule here:

- The mark names the wrong part of the right document. The other passages of a cited document
  count too, and the mark is moved to the one that states the figure.
- The source writes the figure in words ("lima medali emas"), in the title, or in a table that
  is "dalam jutaan Rupiah".
- The figure adds up counts of one thing in one sentence: 18 hari and 8 hari are 26 hari.

The first layer also took any "20" in a source as proof of any other "20". A small count now has
to count the same thing: "20 medali emas" is not supported by "20 cabang olahraga".
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import cached_property

from indoground.layer.formatter import latex_to_text
from indoground.layer.number_words import find_number_words
from indoground.layer.passages import Passage
from indoground.layer.sentences import CITATION, split_sentences
from indoground.parse_id import (
    ParsedNumber,
    find_dates,
    find_numbers,
    find_periods,
    find_times,
    find_urls,
    normalize_text,
)

SLACK = 0.005  # half a percent: "Rp1,25 triliun" for Rp1.253 miliar
EXACT = 1e-9
SMALL_COUNT = 100  # a bare whole number below this needs its noun
CLOSE_SHARE = 0.5  # share of a claim's words that a sentence of another document must hold
_WORD = re.compile(r"[^\W\d_]{3,}")
_BREAK = re.compile(r"\d|[.,;:()\n]")
_PLAIN = re.compile(r"\d+")
_NEXT_WORD = re.compile(r"\s*(?:\([^()]*\)|\))?\s*([^\W\d_]+)")
_YEAR = re.compile(r"(?:19|20)\d{2}")
_YEARS = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
# "UU Nomor 27 Tahun 2022", "PMK 101/PMK.010/2016": the number is part of a name.
_NAMED = re.compile(r"(?i)\s*(?:tahun\s*|/(?:[\w.\-]+/)?\s*)((?:19|20)\d{2})(?!\d)")
_COMMON = frozenset(
    "ada adalah agar atas atau bagi bahwa dalam dan dari dengan hanya hingga ialah ini itu juga"
    " karena kepada kurang lebih maka menjadi oleh pada para per sampai sebagai sebanyak sebesar"
    " sebuah secara sejak sejumlah sekitar selama seluruh serta tahun telah terdapat terdiri total"
    " totalnya untuk yaitu yakni yang akan sudah masing orang jumlah jumlahnya".split()
)
_TABLE_SCALE = re.compile(
    r"(?i)\bdalam\s+(?P<id>ribuan|jutaan|miliaran|ribu|juta|miliar)\s+rupiah\b"
    r"|\bin\s+(?P<en>thousands|millions|billions)\s+of\s+(?:indonesian\s+)?rupiah\b"
)
_SCALES = {
    **{"ribu": 1e3, "ribuan": 1e3, "thousands": 1e3, "juta": 1e6, "jutaan": 1e6, "millions": 1e6},
    **{"miliar": 1e9, "miliaran": 1e9, "billions": 1e9},
}
_TABLE_FIGURE = 1000  # smaller numbers in a table are notes, pages and percentages


def readable(text: str) -> str:
    """Plain characters without `[n]` marks. The marks leave blanks, so places stay the same."""
    text = normalize_text(latex_to_text(text))  # "$2{,}71\\%$" is 2,71%
    return CITATION.sub(lambda m: " " * len(m[0]), text)


def _not_figures(text: str) -> list[tuple[int, int]]:
    finders = (find_dates, find_times, find_periods, find_urls)
    return [(found.start, found.end) for find in finders for found in find(text)]


def figures(text: str) -> list[ParsedNumber]:
    """Amounts, percentages and counts: not dates, clock times, years, periods or `[n]` marks."""
    text = readable(text)
    found = find_numbers(text, _not_figures(text))
    return [n for n in found if not (n.unit is None and _YEAR.fullmatch(n.text))]


def words_of(text: str) -> frozenset[str]:
    """The words that say what a text is about, without "-nya"."""
    found = (w.lower() for w in _WORD.findall(CITATION.sub(" ", text)))
    return frozenset(w.removesuffix("nya") for w in found if w not in _COMMON)


def _near(text: str, start: int, end: int) -> frozenset[str]:
    """The words around a number that say what it counts: three after it, two before it. Another
    number or the end of the clause closes the view."""
    after = _BREAK.split(text[end:], maxsplit=1)[0]
    before = _BREAK.split(text[:start][::-1], maxsplit=1)[0][::-1]
    following = [w for w in _WORD.findall(after) if w.lower() not in _COMMON][:3]
    leading = [w for w in _WORD.findall(before) if w.lower() not in _COMMON][-2:]
    return words_of(" ".join((*leading, *following)))


def _first_after(text: str, end: int) -> str | None:
    """The word after a number: "tahun" in "19 tahun" and in "19 (sembilan belas) tahun"."""
    word = _NEXT_WORD.match(text, end)
    return word[1].lower() if word else None


def _in_a_date(text: str, number: ParsedNumber) -> bool:
    """Part of "18/8"."""
    return "/" in (text[number.start - 1 : number.start], text[number.end : number.end + 1])


def is_small_count(number: ParsedNumber) -> bool:
    bare = number.unit is None and bool(_PLAIN.fullmatch(number.text.strip()))
    return bare and 0 < number.value < SMALL_COUNT


def _same(a: ParsedNumber, value: float, unit: str | None, slack: float = SLACK) -> bool:
    if None not in (a.unit, unit) and a.unit != unit:
        return False
    left, right = abs(a.value), abs(value)
    return abs(left - right) <= slack * max(left, right)


@dataclass(frozen=True)
class Figure:
    """A figure of an answer, with what it counts."""

    number: ParsedNumber
    near: frozenset[str]
    counted: str | None  # the word right after it
    named: str | None  # the year of a law, when the figure is the number of that law

    @classmethod
    def of(cls, number: ParsedNumber, sentence: str) -> Figure:
        counted = _first_after(sentence, number.end)
        # "Jumlah provinsi di Indonesia adalah 38": what it counts is somewhere before it.
        near = _near(sentence, number.start, number.end) if counted else words_of(sentence)
        law = _NAMED.match(sentence, number.end) if number.unit is None else None
        return cls(number, near, counted, law[1] if law else None)


@dataclass
class _Line:
    """One sentence of a source."""

    text: str
    numbers: list[ParsedNumber]

    @cached_property
    def words(self) -> frozenset[str]:
        return words_of(self.text)

    def counts(self, figure: Figure) -> bool:
        """The number, counting the same thing."""
        return any(
            _same(n, figure.number.value, figure.number.unit)
            and not _in_a_date(self.text, n)
            and (
                figure.near & _near(self.text, n.start, n.end)
                or (figure.counted and figure.counted == _first_after(self.text, n.end))
            )
            for n in self.numbers
        )

    def holds(self, claim: frozenset[str]) -> bool:
        return bool(claim) and len(claim & self.words) >= CLOSE_SHARE * len(claim)

    def names(self, figure: Figure) -> bool:
        """The same law: its number with its year."""
        return any(
            _same(n, figure.number.value, None)
            and (law := _NAMED.match(self.text, n.end))
            and law[1] == figure.named
            for n in self.numbers
        )

    def adds_up(self, figure: Figure) -> bool:
        """Whether the figure is the sum of neighbouring counts of the same thing."""
        if figure.counted is None or figure.number.unit is not None:
            return False
        parts = [
            n.value
            for n in self.numbers
            if n.unit is None and _first_after(self.text, n.end) == figure.counted
        ]
        return any(
            sum(parts[i:j]) == figure.number.value
            for i in range(len(parts))
            for j in range(i + 2, len(parts) + 1)
        )


@dataclass
class PassageFigures:
    """Every figure a passage states, in any of its forms."""

    passage: Passage
    lines: list[_Line] = field(init=False)
    table: list[float] = field(init=False)

    def __post_init__(self) -> None:
        text = normalize_text(self.passage.text)
        sentences = [self.passage.title, *(s.text for s in split_sentences(text))]
        self.lines = [_Line(s, [*find_numbers(s), *find_number_words(s)]) for s in sentences]
        scale = _TABLE_SCALE.search(re.sub(r"\s+", " ", text))
        self.table = []
        if scale:
            times = _SCALES[(scale["id"] or scale["en"]).lower()]
            self.table = [
                abs(n.value) * times
                for line in self.lines
                for n in line.numbers
                if n.unit is None and abs(n.value) >= _TABLE_FIGURE
            ]

    def states(self, figure: Figure, slack: float = SLACK) -> bool:
        number = figure.number
        if figure.named:
            return any(line.names(figure) for line in self.lines)
        if is_small_count(number):
            return any(line.counts(figure) or line.adds_up(figure) for line in self.lines)
        everything = (n for line in self.lines for n in line.numbers)
        if any(_same(n, number.value, number.unit, slack) for n in everything):
            return True
        if number.unit in (None, "IDR") and any(
            abs(abs(number.value) - value) <= SLACK * value for value in self.table
        ):
            return True
        return any(line.adds_up(figure) for line in self.lines)

    def states_close_by(self, figure: Figure, claim: frozenset[str], years: set[str]) -> bool:
        """The figure in a sentence about the same thing in the same year: for a document that was
        not cited. The number of holidays in 2024 is no proof for 2027."""
        in_title = set(_YEARS.findall(self.passage.title))
        return any(
            line.holds(claim)
            and years <= in_title | set(_YEARS.findall(line.text))
            and any(_same(n, figure.number.value, figure.number.unit, EXACT) for n in line.numbers)
            for line in self.lines
        )


def _document(passage: Passage) -> str:
    return passage.url or passage.chunk_id.split("#")[0]


@dataclass(frozen=True)
class Backing:
    unstated: list[ParsedNumber]  # figures that no source states
    marks: tuple[int, ...]  # the passages the sentence should name


class Evidence:
    def __init__(self, passages: Sequence[Passage]) -> None:
        self.sources = [PassageFigures(p) for p in passages]

    def back(self, sentence: str, cited: tuple[int, ...]) -> Backing:
        """Find each figure: in the cited passages, else in another part of a cited document, else
        in a sentence of another document that says the same thing."""
        text = about = readable(sentence)
        for start, end in _not_figures(text):
            about = about[:start] + " " * (end - start) + about[end:]
        claim, years = words_of(about), set(_YEARS.findall(text))
        named = [s for s in self.sources if s.passage.number in cited]
        documents = {_document(s.passage) for s in named}
        siblings = [s for s in self.sources if s not in named and _document(s.passage) in documents]
        others = [s for s in self.sources if s not in named and s not in siblings]
        unstated: list[ParsedNumber] = []
        used: set[int] = set()
        moved: set[int] = set()
        for number in figures(sentence):
            figure = Figure.of(number, text)
            there = [s for s in named if s.states(figure)]
            if there:
                used |= {s.passage.number for s in there}
                continue
            # Away from the cited passage a rounded figure proves too little.
            near = [s for s in siblings if s.states(figure, EXACT)]
            near = near or [s for s in others if s.states_close_by(figure, claim, years)]
            if near:
                best = max(near, key=lambda s: max(len(line.words & claim) for line in s.lines))
                moved.add(best.passage.number)
            elif cited or not any(s.states(figure) for s in self.sources):
                unstated.append(number)
        if not moved:
            return Backing(unstated, cited)
        new = {_document(s.passage) for s in self.sources if s.passage.number in moved}
        # A mark on another part of the document that turned out to hold the figure is wrong.
        kept = {
            s.passage.number
            for s in named
            if s.passage.number in used or _document(s.passage) not in new
        }
        return Backing(unstated, tuple(sorted(kept | moved)))
