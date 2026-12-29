"""BM25 and dense rankings over the passages, merged by reciprocal rank fusion (SPEC 11 step 3)."""

from __future__ import annotations

import datetime as dt
import math
import re
import unicodedata
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np
import yaml
from pydantic import BaseModel, ConfigDict, Field
from rank_bm25 import BM25Okapi

from indoground.corpus.chunk import Chunk
from indoground.corpus.embed import EmbedderSettings, VectorStore

SearchMode = Literal["bm25", "dense", "hybrid"]


class PassageSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    words: int = Field(gt=0)
    overlap: int = Field(ge=0)
    max_table_words: int = Field(gt=0)


class FusionSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    k: int = Field(gt=0)
    candidates: int = Field(gt=0)


class RetrievalConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    passages: PassageSettings
    fusion: FusionSettings
    top_k: int = Field(gt=0)
    embedder: EmbedderSettings


def load_retrieval_config(path: Path) -> RetrievalConfig:
    return RetrievalConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")) or {})


# --- words ----------------------------------------------------------------------------------

_TOKEN = re.compile(r"\d+(?:[.,]\d+)*|[^\W\d_]+")
_NUMBERS = {
    **{"1": 1, "2": 2, "3": 3, "4": 4, "i": 1, "ii": 2, "iii": 3, "iv": 4},
    **{"pertama": 1, "kedua": 2, "ketiga": 3, "keempat": 4},
    **{"first": 1, "second": 2, "third": 3, "fourth": 4},
}


def _period_token(words: list[str], i: int) -> str | None:
    """`q3` for "kuartal III", "triwulan ke-3", "third quarter", "Q3"; `1h` for "semester I"."""
    after = words[i + 1 : i + 3]
    if after[:1] == ["ke"]:
        after = after[1:]
    following = _NUMBERS.get(after[0]) if after else None
    before = _NUMBERS.get(words[i - 1]) if i else None
    match words[i]:
        case "kuartal" | "triwulan" | "q":
            return f"q{following}" if following else None
        case "semester" | "paruh":
            return f"{following}h" if following in (1, 2) else None
        case "quarter":
            return f"q{before}" if before else None
        case "half":
            return f"{before}h" if before in (1, 2) else None
    return None


def tokenize(text: str) -> list[str]:
    """Lower-case words and whole numbers, plus one shared spelling for each report period."""
    words = _TOKEN.findall(unicodedata.normalize("NFKC", text).lower())
    return words + [token for i in range(len(words)) if (token := _period_token(words, i))]


# --- search ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    score: float
    # Rank in each list, from 1; None when that list did not return the passage.
    bm25_rank: int | None = None
    dense_rank: int | None = None


def _keyword_index(documents: list[list[str]]) -> BM25Okapi:
    """BM25 with Lucene's word weights, ln(1 + (N - n + 0.5) / (n + 0.5)), which are always
    positive. The library's own weight is zero for a word found in half of the documents."""
    index = BM25Okapi(documents)
    found_in = Counter(word for words in documents for word in set(words))
    index.idf = {
        word: math.log(1 + (len(documents) - count + 0.5) / (count + 0.5))
        for word, count in found_in.items()
    }
    return index


def fuse(rankings: Sequence[Sequence[int]], k: int) -> list[tuple[int, float]]:
    """Reciprocal rank fusion: each list gives 1 / (k + rank)."""
    scores: dict[int, float] = {}
    for ranking in rankings:
        for rank, position in enumerate(ranking, start=1):
            scores[position] = scores.get(position, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda pair: (-pair[1], pair[0]))


class CorpusIndex:
    def __init__(
        self, chunks: Sequence[Chunk], fusion: FusionSettings, vectors: VectorStore | None = None
    ) -> None:
        self.chunks = list(chunks)
        self.fusion = fusion
        documents = [tokenize(chunk.search_text()) for chunk in self.chunks]
        self._bm25 = _keyword_index(documents) if documents else None
        self._matrix: np.ndarray | None = None
        self.vectors = vectors
        if vectors is not None and self.chunks:
            rows = [vectors.get(chunk.search_text()) for chunk in self.chunks]
            if all(row is not None for row in rows):
                self._matrix = np.stack(rows)  # type: ignore[arg-type]

    @property
    def has_dense(self) -> bool:
        """True when every passage has a vector. A partly filled store would hide the others."""
        return self._matrix is not None

    def _bm25_ranking(self, query: str, allowed: np.ndarray) -> list[int]:
        assert self._bm25 is not None
        scores = np.where(allowed, self._bm25.get_scores(tokenize(query)), 0.0)
        order = np.argsort(-scores, kind="stable")[: self.fusion.candidates]
        return [int(i) for i in order if scores[i] > 0]

    def _dense_ranking(self, vector: np.ndarray, allowed: np.ndarray) -> list[int]:
        assert self._matrix is not None
        scores = np.where(allowed, self._matrix @ vector, -np.inf)
        order = np.argsort(-scores, kind="stable")[: self.fusion.candidates]
        return [int(i) for i in order if np.isfinite(scores[i])]

    def search(
        self,
        query: str,
        k: int = 5,
        mode: SearchMode = "bm25",
        vector: np.ndarray | None = None,
        published_by: dt.date | None = None,
        keep: Callable[[Chunk], bool] | None = None,
    ) -> list[Hit]:
        """The best passages. `published_by` leaves out documents published later; documents
        without a date stay in. `keep` limits the search to some of the passages."""
        if not self.chunks:
            return []
        if mode != "bm25" and (vector is None or not self.has_dense):
            raise ValueError(f"mode {mode} needs vectors for the question and every passage")
        allowed = np.array(
            [
                not (published_by and c.published and c.published > published_by)
                and (keep is None or keep(c))
                for c in self.chunks
            ]
        )
        sparse = self._bm25_ranking(query, allowed) if mode != "dense" else []
        dense = self._dense_ranking(vector, allowed) if mode != "bm25" else []  # type: ignore[arg-type]
        sparse_rank = {position: rank for rank, position in enumerate(sparse, start=1)}
        dense_rank = {position: rank for rank, position in enumerate(dense, start=1)}
        return [
            Hit(self.chunks[i], score, sparse_rank.get(i), dense_rank.get(i))
            for i, score in fuse([sparse, dense], self.fusion.k)[:k]
        ]
