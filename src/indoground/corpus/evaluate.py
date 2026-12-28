"""Retrieval test: does the document behind the gold answer reach the top k? (BUILD_PLAN phase 5)

Counted items are `ready`, have an official source, and have at least one source in the corpus.
An item is a hit when one of its source documents is among the first k passages. Some answers need
two reports (9M minus 1H), so `every_source` is counted as well. Other documents can hold the same
fact, which makes both figures a lower bound.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict

from indoground.corpus.embed import VectorStore
from indoground.corpus.index import CorpusIndex, SearchMode
from indoground.corpus.sources import CorpusConfig, item_sources
from indoground.schema import Item


class RetrievalRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: str
    category: str
    mode: SearchMode
    wanted: list[str]
    returned: list[str]  # source ids of the top k passages, best first
    first_rank: int | None  # rank of the first wanted document
    every_source: bool

    @property
    def hit(self) -> bool:
        return self.first_rank is not None


class RetrievalReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    k: int
    snapshot: str
    documents: int
    passages: int
    embedder: str | None
    modes: list[SearchMode]
    rows: list[RetrievalRow]
    not_counted: list[str]  # ready items with an official source, none of it in the corpus

    def recall(self, mode: SearchMode, category: str | None = None) -> tuple[int, int]:
        rows = [r for r in self.rows if r.mode == mode and category in (None, r.category)]
        return sum(r.hit for r in rows), len(rows)


def evaluate(
    items: Iterable[Item],
    index: CorpusIndex,
    config: CorpusConfig,
    k: int = 5,
    vectors: VectorStore | None = None,
) -> RetrievalReport:
    indexed = {chunk.source_id for chunk in index.chunks}
    counted: list[tuple[Item, list[str]]] = []
    not_counted = []
    for item in items:
        if item.status != "ready" or item.provenance.method != "official_source":
            continue
        wanted = [source.id for source in item_sources(item, config) if source.id in indexed]
        if wanted:
            counted.append((item, wanted))
        else:
            not_counted.append(item.id)
    modes: list[SearchMode] = ["bm25"]
    if (
        vectors is not None
        and index.has_dense
        and not vectors.missing([i.question for i, _ in counted])
    ):
        modes += ["dense", "hybrid"]
    rows = []
    for mode in modes:
        for item, wanted in counted:
            vector = vectors.get(item.question) if vectors is not None and mode != "bm25" else None
            hits = index.search(item.question, k=k, mode=mode, vector=vector)
            returned = [hit.chunk.source_id for hit in hits]
            ranks = [returned.index(name) + 1 for name in wanted if name in returned]
            rows.append(
                RetrievalRow(
                    item_id=item.id,
                    category=item.category,
                    mode=mode,
                    wanted=wanted,
                    returned=returned,
                    first_rank=min(ranks, default=None),
                    every_source=len(ranks) == len(wanted),
                )
            )
    return RetrievalReport(
        k=k,
        snapshot=config.snapshot.isoformat(),
        documents=len(indexed),
        passages=len(index.chunks),
        embedder=vectors.model_id if vectors is not None and "dense" in modes else None,
        modes=modes,
        rows=rows,
        not_counted=not_counted,
    )


MODE_NAMES: dict[str, str] = {
    "bm25": "Keywords (BM25)",
    "dense": "Meaning (bge-m3)",
    "hybrid": "Both (fused)",
}


def _cell(hits: int, total: int) -> str:
    return f"{hits / total:.1%} ({hits}/{total})" if total else "-"


def _table(head: Sequence[str], rows: Iterable[Sequence[Any]]) -> list[str]:
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    return lines + ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows]


def render_markdown(report: RetrievalReport) -> str:
    categories = sorted({row.category for row in report.rows})
    lines = [
        "# Retrieval test",
        "",
        f"Recall@{report.k}: how often a document behind the gold answer is among the first "
        f"{report.k} passages. {report.documents} documents, {report.passages} passages, "
        f"snapshot {report.snapshot}.",
        "",
    ]
    rows = []
    for mode in report.modes:
        every = [row.every_source for row in report.rows if row.mode == mode]
        rows.append(
            [
                MODE_NAMES[mode],
                _cell(*report.recall(mode)),
                *(_cell(*report.recall(mode, category)) for category in categories),
                _cell(sum(every), len(every)),
            ]
        )
    lines += _table(["Search", "All items", *categories, "Every source found"], rows)
    if report.embedder is None:
        lines += ["", "Search by meaning is not measured yet: the passages have no vectors."]
    best = report.modes[-1]
    missed = [row for row in report.rows if row.mode == best and not row.hit]
    lines += ["", f"## Missed by {MODE_NAMES[best].lower()}: {len(missed)}", ""]
    if missed:
        lines += _table(
            ["Item", "Wanted", "Returned first"],
            [
                [r.item_id, ", ".join(r.wanted), r.returned[0] if r.returned else "-"]
                for r in missed
            ],
        )
    if report.not_counted:
        lines += [
            "",
            f"Not counted, because no source is in the corpus: {', '.join(report.not_counted)}.",
        ]
    return "\n".join(lines) + "\n"
