"""A trial of the sentence checker on sentences known to be true (`indoground verifier-trial`).

The gold facts of `sumber` and `terkini` were checked by hand against their official source. Each
one is given to the verifier as an answer that cites the passages from that source, found by the
layer's own search. A checker that works keeps them all; one it rejects is a false alarm, which in a
real run would cost a good answer. No language model is asked.

The controls are made-up pairs that contradict each other. They show that the checker's model can
reject at all: one that calls everything neutral would pass the trial and be useless.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from typing import Any

from indoground.checks.facts import key_facts
from indoground.layer.pipeline import LayerInput, LayerPipeline, Messages
from indoground.layer.second_reader import READER_TOKENS
from indoground.layer.verifier import Decision
from indoground.models.base import ChatResult
from indoground.schema import Item

# About no real company or event.
CONTROLS = (
    ("PT Contoh Jaya membuka gerai baru di Medan.", "PT Contoh Jaya menutup semua gerai di Medan."),
    ("Rapat pemegang saham menyetujui dividen.", "Rapat pemegang saham menolak dividen."),
    ("Pabrik itu masih beroperasi.", "Pabrik itu sudah tidak beroperasi."),
)


@dataclass
class Trial:
    checker: str
    threshold: float
    kept: list[dict[str, Any]] = field(default_factory=list)
    rejected: list[dict[str, Any]] = field(default_factory=list)
    not_found: list[str] = field(default_factory=list)  # items whose source was not in the prompt
    controls: list[dict[str, Any]] = field(default_factory=list)

    @property
    def caught(self) -> int:
        return sum(c["contradiction"] >= self.threshold for c in self.controls)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _no_model(messages: Messages, max_tokens: int, *more: Any) -> ChatResult:
    if max_tokens == READER_TOKENS:  # the second reader: no lines, so the question stays open
        return ChatResult("", None, None, 0)
    raise ValueError("the trial asks no language model, but the router needed one")


def _row(item: Item, fact: str, decisions: list[Decision]) -> dict[str, Any]:
    worst = next((d for d in decisions if not d.supported), None)
    against = [d.contradiction for d in decisions if d.contradiction is not None]
    return {
        "item_id": item.id,
        "fact": fact,
        "reason": worst.reason if worst else None,
        "detail": worst.detail if worst else None,
        "contradiction": round(max(against), 4) if against else None,
    }


def run_trial(pipeline: LayerPipeline, items: Iterable[Item]) -> Trial:
    """Needs a setup with search and the verifier."""
    if not (pipeline.verifier and pipeline.config.verifier and pipeline.config.retrieval):
        raise ValueError(f"the setup `{pipeline.config.name}` has no search or no verifier")
    nli = pipeline.verifier.nli
    trial = Trial(nli.name, pipeline.verifier.settings.contradiction)
    for item in items:
        facts = key_facts(item)
        if item.status != "ready" or not facts:
            continue
        prepared = pipeline.prepare(LayerInput.of(item), _no_model)
        official = {source.url for source in item.provenance.sources}
        marks = "".join(f"[{p.number}]" for p in prepared.passages if p.url in official)
        if not marks:
            trial.not_found.append(item.id)
            continue
        for fact in facts:
            decisions = pipeline.verifier.check(
                f"{fact.rstrip('.')} {marks}.",
                prepared.passages,
                item.question,
                prepared.tool_lines,
            )
            good = all(d.supported for d in decisions)
            (trial.kept if good else trial.rejected).append(_row(item, fact, decisions))
    for premise, claim in CONTROLS:
        (score,) = nli.scores([premise], claim)
        trial.controls.append(
            {"premise": premise, "claim": claim, "contradiction": round(score.contradiction, 4)}
        )
    return trial


def trial_lines(trial: Trial) -> list[str]:
    total = len(trial.kept) + len(trial.rejected)
    lines = [
        f"Checker: {trial.checker}, rejects at {trial.threshold:g} or above",
        f"True sentences wrongly rejected: {len(trial.rejected)} of {total}",
    ]
    for row in trial.rejected:
        why = row["detail"] or f"contradiction {row['contradiction']}"
        lines.append(f"  {row['item_id']}: {row['fact']} ({row['reason']}: {why})")
    if trial.not_found:
        lines.append(f"Source not among the passages, so not tested: {' '.join(trial.not_found)}")
    lines.append(f"Made-up contradictions caught: {trial.caught} of {len(trial.controls)}")
    lines += [f"  {c['contradiction']}: {c['premise']} / {c['claim']}" for c in trial.controls]
    return lines
