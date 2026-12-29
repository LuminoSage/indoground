"""Search for questions about one company's figures (layer 0.2, SPEC 11 step 3).

Reports of different companies use the same words, so the plain search answers a question about
GoTo with pages of Astra. When the question names a company of the library, only its reports are
searched. A question about one quarter often needs two reports (nine months and half a year), so
the reports of each period take turns.
"""

from __future__ import annotations

from itertools import chain, zip_longest

import numpy as np

from indoground.corpus.index import CorpusIndex, Hit, SearchMode
from indoground.layer.passages import Passage
from indoground.layer.period import PeriodRequest, company_match, company_of, needed_periods


class CompanyReports:
    def __init__(self, index: CorpusIndex) -> None:
        self.index = index
        self._company = {
            chunk.chunk_id: company_of(Passage.of(1, chunk))
            for chunk in index.chunks
            if chunk.period
        }

    def named_in(self, question: str) -> str | None:
        """The one company of the library that the question is about."""
        scores = {name: company_match(question, name) for name in set(self._company.values())}
        best = max(scores.values(), default=0)
        names = [name for name, score in scores.items() if score == best]
        return names[0] if best and len(names) == 1 else None

    def search(
        self,
        question: str,
        request: PeriodRequest,
        k: int,
        mode: SearchMode,
        vector: np.ndarray | None,
    ) -> list[Hit]:
        """Empty when the question names no company of the library."""
        company = self.named_in(question)
        if company is None:
            return []

        def ranked(label: str | None) -> list[Hit]:
            return self.index.search(
                question,
                k=k,
                mode=mode,
                vector=vector,
                keep=lambda chunk: (
                    self._company.get(chunk.chunk_id) == company and label in (None, chunk.period)
                ),
            )

        labels = [f"{code}-{year}" for code, year in needed_periods(request)]
        turns = chain.from_iterable(zip_longest(*map(ranked, labels)))
        hits = {hit.chunk.chunk_id: hit for hit in chain(turns, ranked(None)) if hit}
        return list(hits.values())[:k]
