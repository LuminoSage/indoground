"""The numbered passages an answer may cite, shared by every stage of the layer."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from indoground.corpus.chunk import Chunk, period_words
from indoground.schema import ContextDoc

DOCUMENT_PREFIX = "doc:"  # chunk ids of an item's own documents


@dataclass(frozen=True)
class Passage:
    number: int  # as cited: [1]
    chunk_id: str
    title: str
    publisher: str
    url: str | None
    published: dt.date | None
    text: str
    period: str | None = None

    @classmethod
    def of(cls, number: int, chunk: Chunk) -> Passage:
        return cls(
            number=number,
            chunk_id=chunk.chunk_id,
            title=chunk.title,
            publisher=chunk.publisher,
            url=chunk.url or None,
            published=chunk.published,
            text=chunk.text,
            period=chunk.period,
        )

    def prompt_text(self) -> str:
        about = [self.publisher]
        if self.published:
            about.append(self.published.isoformat())
        if self.period:
            about.append(f"periode {period_words(self.period)}")
        return f"[{self.number}] {self.title} ({', '.join(about)})\n{self.text}"


def document_chunk(doc: ContextDoc) -> Chunk:
    """An item's own document in the form the index searches. A synthetic one has no URL."""
    return Chunk(
        chunk_id=DOCUMENT_PREFIX + doc.doc_id,
        source_id=DOCUMENT_PREFIX + doc.doc_id,
        title=doc.title,
        publisher=doc.publisher,
        url=doc.source_url or "",
        published=doc.published,
        text=doc.text,
    )
