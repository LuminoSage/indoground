"""Passages of about 350 words with a 50-word overlap; tables are kept whole (SPEC 12).

A table longer than `max_table_words` cannot be one passage without crowding out the others in an
8k-token prompt, so it is cut between rows, and every part repeats the lines above its figures.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Iterable
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict

from indoground.corpus.extract import Block
from indoground.corpus.sources import CorpusSource

# What people call the report that has this period code. A nine-month report is the third-quarter
# report, although its text may only say "sembilan bulan" or "30 September".
_PERIOD_WORDS = {
    "Q1": "kuartal I",
    "Q2": "kuartal II",
    "Q3": "kuartal III",
    "Q4": "kuartal IV",
    "1H": "semester I, kuartal II",
    "9M": "sembilan bulan, kuartal III",
    "FY": "setahun penuh, kuartal IV",
}


def period_words(period: str) -> str:
    """ "9M-2026" -> "9M 2026, sembilan bulan, kuartal III"."""
    code, _, year = period.partition("-")
    return ", ".join(part for part in (f"{code} {year}", _PERIOD_WORDS.get(code)) if part)


class Chunk(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chunk_id: str
    source_id: str
    title: str
    publisher: str
    url: str
    published: dt.date | None = None
    period: str | None = None
    page: int | None = None
    text: str

    def search_text(self) -> str:
        """What the indexes see: a passage alone rarely names its company, year or period."""
        about = [self.title, self.publisher, period_words(self.period) if self.period else ""]
        return "\n".join(part for part in (*about, self.text) if part)


@dataclass(frozen=True)
class ChunkSettings:
    words: int = 350
    overlap: int = 50
    max_table_words: int = 500


@dataclass(frozen=True)
class _Unit:
    text: str
    page: int | None
    table: bool = False
    heading: bool = False

    @property
    def words(self) -> int:
        return len(self.text.split())


_FIGURE = re.compile(r"\d{1,3}(?:[.,]\d{3})+|\d+[.,]\d+")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[\"'(\u201c]?[A-Z0-9])")


def _split_text(text: str, limit: int) -> list[str]:
    """Sentences grouped up to the limit; a longer sentence is cut by words."""
    pieces: list[str] = []
    current: list[str] = []
    for sentence in _SENTENCE_END.split(text):
        words = sentence.split()
        while words:
            room = limit - len(current)
            if len(words) > room and current and len(words) <= limit:
                pieces.append(" ".join(current))
                current = []
                continue
            current += words[:room]
            words = words[room:]
            if len(current) >= limit:
                pieces.append(" ".join(current))
                current = []
    if current:
        pieces.append(" ".join(current))
    return pieces


def _header_rows(rows: list[str]) -> list[str]:
    """Title and column headings: the rows above the first figure such as 243.869 or 5,47."""
    first = next((i for i, row in enumerate(rows[:9]) if _FIGURE.search(row)), 1)
    return rows[: max(first, 1)]


def _split_table(text: str, limit: int) -> list[str]:
    rows = text.split("\n")
    if len(text.split()) <= limit:
        return [text]
    head = _header_rows(rows)
    if len(" ".join(head).split()) > limit // 3:
        head = rows[:1]
    head_words = len(" ".join(head).split())
    parts: list[str] = []
    current: list[str] = []
    count = head_words
    for row in rows[len(head) :]:
        size = len(row.split())
        if current and count + size > limit:
            parts.append("\n".join(head + current))
            current, count = [], head_words
        current.append(row)
        count += size
    if current:
        parts.append("\n".join(head + current))
    return parts


def _units(blocks: Iterable[Block], settings: ChunkSettings) -> list[_Unit]:
    units = []
    for block in blocks:
        if block.kind == "table":
            parts = _split_table(block.text, settings.max_table_words)
            units += [_Unit(part, block.page, table=True) for part in parts]
        else:
            heading = block.kind == "heading"
            parts = _split_text(block.text, settings.words - settings.overlap)
            units += [_Unit(part, block.page, heading=heading) for part in parts]
    return units


def _tail(units: list[_Unit], words: int) -> list[_Unit]:
    """The end of the finished passage, repeated at the start of the next one."""
    last = units[-1]
    if last.heading:  # a heading belongs to what follows it
        return [last]
    if last.table or not words:
        return []
    return [_Unit(" ".join(last.text.split()[-words:]), last.page)]


def chunk_source(
    source: CorpusSource, blocks: list[Block], settings: ChunkSettings | None = None
) -> list[Chunk]:
    settings = settings or ChunkSettings()
    groups: list[tuple[list[_Unit], list[_Unit]]] = []  # (repeated, new)
    repeated: list[_Unit] = []
    new: list[_Unit] = []
    for unit in _units(blocks, settings):
        if new and sum(u.words for u in repeated + new) + unit.words > settings.words:
            groups.append((repeated, new))
            repeated, new = _tail(new, settings.overlap), []
            if unit.table and sum(u.words for u in repeated) + unit.words > settings.words:
                repeated = [u for u in repeated if u.heading]
        new.append(unit)
    if new:
        groups.append((repeated, new))
    return [
        Chunk(
            chunk_id=f"{source.id}#{number:03d}",
            source_id=source.id,
            title=source.title,
            publisher=source.publisher,
            url=source.url,
            published=source.published,
            period=source.period,
            page=new[0].page,
            text="\n".join(unit.text for unit in repeated + new),
        )
        for number, (repeated, new) in enumerate(groups, start=1)
    ]
