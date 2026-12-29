"""The passages for a question (SPEC 11 step 3).

Documents that came with the question are always used, before anything the search finds: they are
what the user is asking about. The corpus fills the places that are left.

The corpus is frozen at one snapshot date, which stands in for a filter by each item's `as_of`.
Search by meaning needs a vector for the question and for every passage. Vectors come from the
stored file, then from the embedding model when its server runs. Without them the search uses
keywords only, and the trace says so.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from indoground.corpus.build import CHUNKS_FILE, VECTORS_FILE, read_chunks
from indoground.corpus.embed import Embedder, EmbedError, OllamaEmbedder, VectorStore
from indoground.corpus.index import CorpusIndex, Hit, RetrievalConfig, SearchMode
from indoground.io import sha256_file
from indoground.layer.company_search import CompanyReports
from indoground.layer.passages import Passage, document_chunk
from indoground.layer.period import PeriodRequest
from indoground.schema import ContextDoc


@dataclass(frozen=True)
class Found:
    passages: list[Passage]
    hits: list[Hit | None]  # None for a document that came with the question
    mode: SearchMode

    def trace(self) -> list[dict[str, Any]]:
        return [
            {
                "number": passage.number,
                "chunk_id": passage.chunk_id,
                "score": round(hit.score, 6) if hit else None,
                "bm25_rank": hit.bm25_rank if hit else None,
                "dense_rank": hit.dense_rank if hit else None,
                "publisher": passage.publisher,
                "published": passage.published.isoformat() if passage.published else None,
                "period": passage.period,
                "url": passage.url,
            }
            for passage, hit in zip(self.passages, self.hits, strict=True)
        ]


@dataclass
class Retriever:
    index: CorpusIndex
    embedder: Embedder | None = None
    corpus_sha256: str | None = None
    _no_embedder: bool = field(default=False, init=False)
    _reports: CompanyReports | None = field(default=None, init=False)

    @classmethod
    def load(cls, corpus_dir: Path, settings: RetrievalConfig) -> Retriever:
        """Raises `CorpusNotBuilt` when there are no passages yet."""
        vectors = VectorStore.load(corpus_dir / VECTORS_FILE)
        index = CorpusIndex(read_chunks(corpus_dir), settings.fusion, vectors)
        embedder = OllamaEmbedder.create(settings.embedder)
        return cls(index, embedder, sha256_file(corpus_dir / CHUNKS_FILE))

    @classmethod
    def empty(cls, settings: RetrievalConfig) -> Retriever:
        """For a machine without a corpus: every search finds nothing, and the answer says so."""
        return cls(CorpusIndex([], settings.fusion))

    def describe(self) -> dict[str, Any]:
        """What the manifest records about the corpus."""
        vectors = self.index.vectors
        return {
            "passages": len(self.index.chunks),
            "chunks_sha256": self.corpus_sha256,
            "embedder": vectors.model_id if vectors is not None and self.index.has_dense else None,
        }

    def _query_vector(self, question: str) -> np.ndarray | None:
        store = self.index.vectors
        if store is None or not self.index.has_dense:
            return None
        if store.missing([question]) and self.embedder is not None and not self._no_embedder:
            try:
                if isinstance(self.embedder, OllamaEmbedder):
                    self.embedder.check_model()
                store.fill([question], self.embedder)
            except EmbedError:
                self._no_embedder = True  # ask a missing server once, not for every question
        return store.get(question)

    def search(
        self,
        question: str,
        documents: Sequence[ContextDoc] = (),
        k: int = 5,
        request: PeriodRequest | None = None,
    ) -> Found:
        """With `request`, a question about a company of the library gets that company's reports
        only (layer 0.2)."""
        own = [document_chunk(doc) for doc in documents]
        links = {chunk.url for chunk in own if chunk.url}  # the corpus may hold the same page
        vector = self._query_vector(question)
        mode: SearchMode = "bm25" if vector is None else "hybrid"
        everything = len(self.index.chunks) or 1
        ranked: list[Hit] = []
        if request is not None:
            self._reports = self._reports or CompanyReports(self.index)
            ranked = self._reports.search(question, request, everything, mode, vector)
        ranked = ranked or self.index.search(question, k=everything, mode=mode, vector=vector)
        hits = [hit for hit in ranked if hit.chunk.url not in links][: max(0, k - len(own))]
        chunks = [*own, *(hit.chunk for hit in hits)]
        passages = [Passage.of(number, chunk) for number, chunk in enumerate(chunks, start=1)]
        return Found(passages, [*([None] * len(own)), *hits], mode)
