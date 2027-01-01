"""Saved answers through a changed layer, without a model (`indoground layer-replay`).

A run keeps every reply of the model. When a layer setup makes the same prompt, the reply would be
the same too, so the steps after it (the figure check, the source numbers, the clean-up) can be run
again on the saved text. Where the new setup makes another prompt, or asks a second time for
another reason, the answer is not known and the replay says so instead of guessing.

The wrong-figure trial is the other half. A check that accepts more right answers may also accept
more wrong ones, so it changes the figures in accepted sentences and counts what gets through.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from typing import Any, Literal

from indoground.layer.evidence import figures, readable
from indoground.layer.pipeline import (
    ROUTER_TOKENS,
    LayerInput,
    LayerPipeline,
    Messages,
    Prepared,
    with_corrections,
)
from indoground.layer.router import MODEL_WORDS
from indoground.layer.verifier import NliScore, Verifier
from indoground.models.base import ChatResult
from indoground.parse_id import ParsedNumber
from indoground.schema import Generation, Item

Status = Literal["same", "changed", "new prompt", "new question"]


class NeedsModel(Exception):
    """The saved run holds no reply to this prompt."""


class SavedScores:
    """The contradiction scores of the run, for the same sentences. Others count as neutral."""

    name = "saved-scores"

    def __init__(self, generation: Generation) -> None:
        self.unknown = 0
        self._scores = {
            decision["sentence"]: decision
            for attempt in (generation.trace or {}).get("attempts", [])
            for decision in attempt["decisions"]
            if decision["contradiction"] is not None
        }

    def scores(self, premises: Sequence[str], hypothesis: str) -> list[NliScore]:
        saved = self._scores.get(hypothesis)
        if saved is None:
            self.unknown += 1
            return [NliScore(0.0, 1.0, 0.0) for _ in premises]
        against, entailed = saved["contradiction"], saved["entailment"]
        return [NliScore(entailed, 1.0 - entailed - against, against) for _ in premises]

    def versions(self) -> dict[str, str]:
        return {}


@dataclass(frozen=True)
class Replayed:
    item_id: str
    status: Status
    before: str
    after: str | None
    calls_before: int
    calls_after: int | None
    words_before: int  # written by the model
    words_after: int | None
    unknown_scores: int = 0  # sentences without a saved contradiction score


class _SavedReplies:
    """Stands in for the model."""

    def __init__(self, generation: Generation) -> None:
        self.trace: Mapping[str, Any] = generation.trace or {}
        self.prepared: Prepared | None = None
        self.used: list[str] = []

    def route(self, messages: Messages, max_tokens: int) -> ChatResult:
        """The router's question. Only its result was saved, so the matching word is the reply.
        A second reading of the reports is saved as it was, when the documents may be published."""
        if max_tokens != ROUTER_TOKENS:
            tools = (t for t in self.trace["tools"] if t["tool"] == "second_reader")
            reply = next(tools, {}).get("reply")
            if reply is None:
                raise NeedsModel("no second reading was saved")
            return ChatResult(reply, None, None, 0)
        intents = self.trace["intents"] if self.trace["routed_by"] == "model" else []
        words = [word for word, intent in MODEL_WORDS.items() if intent in intents]
        return ChatResult(" ".join(words), None, None, 0)

    def __call__(self, messages: Messages, max_tokens: int, stop: Sequence[str] = ()) -> ChatResult:
        assert self.prepared is not None
        attempts = self.trace["attempts"]
        at = len(self.used)
        if at >= len(attempts):
            raise NeedsModel("no second reply was saved")
        if at and messages != with_corrections(
            self.prepared.messages, attempts[at - 1]["problems"]
        ):
            raise NeedsModel("the second reply answered another correction")
        ends = [found for text in stop if (found := attempts[at]["output"].find(text)) >= 0]
        self.used.append(attempts[at]["output"][: min(ends, default=None)])
        return ChatResult(self.used[-1], None, None, 0)


def _word_count(texts: Iterable[str]) -> int:
    return sum(len(text.split()) for text in texts)


def replay_one(pipeline: LayerPipeline, item: Item, saved: Generation) -> Replayed:
    if saved.trace is None:
        raise ValueError(f"{saved.run_id} is not a layer run")
    attempts = saved.trace["attempts"]
    before = Replayed(
        item.id,
        "new prompt",
        saved.output_text,
        None,
        len(attempts),
        None,
        _word_count(a["output"] for a in attempts),
        None,
    )
    scores = SavedScores(saved)
    if pipeline.verifier is not None:
        pipeline = replace(pipeline, verifier=replace(pipeline.verifier, nli=scores))
    replies = _SavedReplies(saved)
    try:
        replies.prepared = prepared = pipeline.prepare(LayerInput.of(item), replies.route)
    except NeedsModel:
        return before
    if prepared.saved_messages() != saved.messages:
        return before
    try:
        result = pipeline.finish(prepared, replies)
    except NeedsModel:
        return replace(before, status="new question")
    return replace(
        before,
        status="same" if result.text == saved.output_text else "changed",
        after=result.text,
        calls_after=len(replies.used),
        words_after=_word_count(replies.used),
        unknown_scores=scores.unknown,
    )


# --- Wrong figures --------------------------------------------------------------------------

_SCALE = re.compile(r"(?i)\b(juta|miliar|milyar|triliun)\b")
_OTHER_SCALE = {"juta": "miliar", "miliar": "triliun", "milyar": "triliun", "triliun": "miliar"}


def wrong_versions(sentence: str) -> Iterator[tuple[str, str]]:
    """`(kind, sentence)` with one figure made wrong: one off for a count, another digit or
    another scale word for an amount."""
    text = readable(sentence)
    if len(text) != len(sentence):
        return  # LaTeX: the places of the figures are not known

    def instead(number: ParsedNumber, wrong: str) -> str:
        return sentence[: number.start] + wrong + sentence[number.end :]

    for number in figures(sentence):
        written = sentence[number.start : number.end]
        if text[number.end : number.end + 1] in ("-", "–"):
            continue  # the first day in "23-24 April"
        if number.unit is None and written.isdigit() and number.value < 100:
            yield "count", instead(number, str(int(written) + 1))
            continue
        first = re.search(r"[1-9]", written)
        if first:
            digit = "2" if first[0] == "1" else str(int(first[0]) - 1)
            yield (
                "digit",
                instead(number, written[: first.start()] + digit + written[first.end() :]),
            )
        scale = _SCALE.search(written)
        if scale:
            other = _OTHER_SCALE[scale[0].lower()]
            yield (
                "scale",
                instead(number, written[: scale.start()] + other + written[scale.end() :]),
            )


@dataclass
class WrongFigures:
    tried: dict[str, int] = field(default_factory=dict)
    accepted: dict[str, int] = field(default_factory=dict)
    examples: list[dict[str, str]] = field(default_factory=list)


def try_wrong_figures(
    pipeline: LayerPipeline, pairs: Iterable[tuple[Item, Generation]]
) -> WrongFigures:
    """Every accepted sentence with a source number and a figure, once per wrong version."""
    if pipeline.verifier is None:
        raise ValueError(f"the setup `{pipeline.config.name}` has no verifier")
    trial = WrongFigures()
    seen: set[tuple[str, str]] = set()
    for item, saved in pairs:
        verifier: Verifier = replace(pipeline.verifier, nli=SavedScores(saved))
        replies = _SavedReplies(saved)
        try:
            prepared = pipeline.prepare(LayerInput.of(item), replies.route)
        except NeedsModel:
            continue
        if not (prepared.grounded and prepared.passages) or not saved.trace:
            continue

        def check(sentence: str, verifier: Verifier = verifier, p: Prepared = prepared) -> bool:
            decisions = verifier.check(sentence, p.passages, p.asked.question, p.tool_lines)
            return all(d.supported for d in decisions)

        used = saved.trace["attempts"][saved.trace["used_attempt"] - 1]
        for decision in used["decisions"]:
            marks = "".join(f"[{n}]" for n in decision["citations"])
            sentence = f"{decision['sentence'].rstrip('. ')} {marks}."
            if not marks or (item.id, sentence) in seen or not check(sentence):
                continue
            seen.add((item.id, sentence))
            for kind, wrong in wrong_versions(sentence):
                trial.tried[kind] = trial.tried.get(kind, 0) + 1
                if check(wrong):
                    trial.accepted[kind] = trial.accepted.get(kind, 0) + 1
                    trial.examples.append({"item_id": item.id, "kind": kind, "sentence": wrong})
    return trial


# --- The report -----------------------------------------------------------------------------


@dataclass(frozen=True)
class ReplayReport:
    setup: str
    answers: list[Replayed]
    wrong: WrongFigures | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def report_lines(report: ReplayReport) -> list[str]:
    statuses = Counter(a.status for a in report.answers)
    known = [a for a in report.answers if a.after is not None]
    twice = [a.item_id for a in known if a.calls_before > 1 and a.calls_after == 1]
    words = sum(a.words_before for a in known), sum(a.words_after or 0 for a in known)
    lines = [
        f"Setup {report.setup}: {len(report.answers)} answers, {statuses['same']} the same, "
        f"{statuses['changed']} changed, {statuses['new prompt']} with a new prompt, "
        f"{statuses['new question']} asked again for another reason",
        f"Second questions no longer needed: {len(twice)} {' '.join(twice)}".rstrip(),
        f"Words written by the model: {words[0]} before, {words[1]} after",
    ]
    if unknown := sum(a.unknown_scores for a in known):
        lines.append(f"Sentences without a saved contradiction score: {unknown}")
    for status in ("changed", "new prompt", "new question"):
        ids = [a.item_id for a in report.answers if a.status == status]
        if ids:
            lines.append(f"{status}: {' '.join(ids)}")
    if report.wrong is not None:
        for kind, tried in sorted(report.wrong.tried.items()):
            accepted = report.wrong.accepted.get(kind, 0)
            lines.append(f"Wrong figures accepted ({kind}): {accepted} of {tried}")
    return lines
