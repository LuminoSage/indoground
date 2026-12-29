"""Shared pieces for the layer tests: a small made-up corpus and scripted models."""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable, Sequence
from typing import Any

from indoground.corpus.chunk import Chunk
from indoground.corpus.index import CorpusIndex, FusionSettings
from indoground.layer.config import LayerConfig
from indoground.layer.pipeline import LayerPipeline, Messages
from indoground.layer.retrieval import Retriever
from indoground.layer.verifier import NliScore, NliSettings, Verifier
from indoground.models.base import ChatResult

FUSION = FusionSettings(k=60, candidates=50)
NLI_SETTINGS = NliSettings(model="stub", revision="0" * 40, model_file_sha256="0" * 64)


def chunk(name: str, text: str, publisher: str = "Badan Contoh", **more: Any) -> Chunk:
    fields: dict[str, Any] = {
        "chunk_id": f"{name}#001",
        "source_id": name,
        "title": name.replace("-", " ").title(),
        "publisher": publisher,
        "url": f"https://contoh.example/{name}",
        "published": dt.date(2030, 11, 3),
        "text": text,
    }
    return Chunk(**(fields | more))


CORPUS = [
    chunk("inflasi-oktober", "Inflasi tahunan pada Oktober 2030 sebesar 2,71 persen."),
    chunk("inflasi-september", "Inflasi tahunan pada September 2030 sebesar 2,20 persen."),
    chunk("wisata", "Jumlah kunjungan wisatawan asing pada Oktober 2030 mencapai 1,2 juta."),
]


class StubNli:
    """Says "contradiction" for the sentences it is told to, "neutral" for the rest."""

    name = "stub-nli"

    def __init__(self, contradicted: Sequence[str] = (), entailed_by: Sequence[str] = ()) -> None:
        self.contradicted, self.entailed_by = contradicted, entailed_by
        self.asked: list[tuple[list[str], str]] = []

    def scores(self, premises: Sequence[str], hypothesis: str) -> list[NliScore]:
        self.asked.append((list(premises), hypothesis))
        against = any(text in hypothesis for text in self.contradicted)
        return [
            NliScore(0.95, 0.03, 0.02)
            if any(text in premise for text in self.entailed_by)
            else NliScore(0.01, 0.04, 0.95)
            if against
            else NliScore(0.1, 0.8, 0.1)
            for premise in premises
        ]

    def versions(self) -> dict[str, str]:
        return {"stub": "1"}


class Script:
    """A model that gives these replies in turn and remembers what it was asked."""

    def __init__(self, *replies: str) -> None:
        self.replies = list(replies)
        self.asked: list[Messages] = []
        self.stops: list[tuple[str, ...]] = []

    def __call__(self, messages: Messages, max_tokens: int, stop: Sequence[str] = ()) -> ChatResult:
        self.asked.append(messages)
        self.stops.append(tuple(stop))
        return ChatResult(self.replies[len(self.asked) - 1], 10, 5, 7, {"done_reason": "stop"})


def config(name: str = "test", **stages: Any) -> LayerConfig:
    on = {"clock": True, "retrieval": True, "period_guard": True}
    return LayerConfig(name=name, **(on | {"verifier": True, "formatter": True} | stages))


def pipeline(
    nli: StubNli | None = None,
    corpus: Sequence[Chunk] = tuple(CORPUS),
    context_tokens: int = 8192,
    **stages: Any,
) -> LayerPipeline:
    return LayerPipeline(
        config=config(**stages),
        context_tokens=context_tokens,
        retriever=Retriever(CorpusIndex(corpus, FUSION)),
        verifier=Verifier(nli or StubNli(), NLI_SETTINGS),
    )


def never(messages: Messages, max_tokens: int) -> ChatResult:
    raise AssertionError("the model must not be asked")


Call = Callable[[Messages, int], ChatResult]
