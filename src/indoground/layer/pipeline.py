"""The grounding layer from question to answer (SPEC 11).

`prepare` runs the tools and builds the prompt; `finish` calls the model, checks the answer, asks
once more when a check fails, and cleans up. Both are separate so the runner can look up its cache
between them. The layer sees a `LayerInput` only: question, channel, server time and documents.
The gold answer, the category and the checks of a benchmark item never reach it.

When no stage has anything to add (a maths question, or a setup with the stage off), the prompt is
exactly the baseline prompt, so a difference in score comes from the layer and nothing else.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from functools import cache
from pathlib import Path
from typing import Any

from indoground.config import GENERATION, SystemConfig
from indoground.corpus.index import load_retrieval_config
from indoground.layer.clock import ClockAnswer, convert_times, current_time
from indoground.layer.config import LayerConfig
from indoground.layer.formatter import plain_text, source_list
from indoground.layer.passages import DOCUMENT_PREFIX, Passage, document_chunk
from indoground.layer.period import (
    Calculation,
    PeriodRequest,
    calculate,
    check_period,
    own_passages,
    read_request,
)
from indoground.layer.report_answer import check_answer, own_words
from indoground.layer.reports import Stated, mentions
from indoground.layer.retrieval import Found, Retriever
from indoground.layer.router import Route, route
from indoground.layer.second_reader import READER_TOKENS, Copied, read_copied, reader_messages
from indoground.layer.sentences import cited_numbers, keep_citations
from indoground.layer.sums import Gap, asked_for, read_report_request, work_out
from indoground.layer.verifier import (
    Decision,
    NumbersOnly,
    TransformersNli,
    Verifier,
    drop_unsupported,
    figures,
    load_nli_settings,
    says_nothing,
    strip_unknown_urls,
)
from indoground.models.base import ChatResult
from indoground.paths import CORPUS_DIR, REFERENCE_DIR, RETRIEVAL_FILE, VERIFIER_FILE
from indoground.prompting import (
    PROMPTS_DIR,
    build_messages,
    chat_messages,
    layer_system_text,
)
from indoground.reference import Gazetteer
from indoground.schema import ContextDoc, Item

Messages = list[dict[str, str]]
# Messages, the token limit of the reply and, in layer 0.2, the texts that end it.
Caller = Callable[..., ChatResult]

ROUTER_TOKENS = 12
NOT_IN_ANSWERS = ("cli.py", "trial.py", "replay.py")  # layer code that never shapes an answer
PROMPT_MARGIN = 512  # chat template marks, the calculation, and the note asking for a correction
_TOKENISH = re.compile(r"[^\W\d_]+|\d|[^\w\s]|_")
# One `[n]` per line and no nested repeats: a model stuck on "[1] [1] [1]" must not hang the run.
_OWN_LIST = re.compile(
    r"(?i)\n[ \t]*(?:#+[ \t]*)?\**(?:daftar[ \t]+)?(?:sumber|referensi)\**[ \t]*:?\**[ \t]*"
    r"(?:\[\d+\][^\n]*)?(?:\n(?:[ \t]*\n)?[ \t]*(?:[-*•]|\d+\.)?[ \t]*\[\d+\][^\n]*)*\s*$"
)

# How the three models start a source list of their own. In the first full runs, 71% to 82% of the
# words of two of them were such lists, written after the answer was finished.
STOP_AT_SOURCES = ("\nSumber:", "\n**Sumber", "\n## Sumber", "\nDaftar sumber:", "\nReferensi:")


@dataclass(frozen=True)
class LayerInput:
    question: str
    channel: str
    now_utc: dt.datetime | None = None
    context_docs: tuple[ContextDoc, ...] = ()
    id: str = "question"

    @classmethod
    def of(cls, item: Item) -> LayerInput:
        return cls(item.question, item.channel, item.now_utc, tuple(item.context_docs), item.id)


@dataclass
class Prepared:
    """The tool results for one question, and the prompt made from them."""

    asked: LayerInput
    messages: Messages
    route: Route | None = None
    clock: ClockAnswer | None = None
    found: Found | None = None
    passages: list[Passage] = field(default_factory=list)  # the ones in the prompt
    grounded: bool = False  # the prompt asks for `[n]` marks
    request: PeriodRequest | None = None
    calculation: Calculation | None = None
    gap: Gap | None = None  # layer 0.3: the reports were read and do not give the figure
    copied: tuple[str, Copied] | None = None  # the reply of the second reader, and what counted
    unsettled: bool = False  # the reports speak of the measure, and code could not settle it
    whole: bool = False  # the reports stand in the prompt from the first word to the last
    router_calls: list[ChatResult] = field(default_factory=list)

    def saved_messages(self) -> Messages:
        """The prompt as runs record it, without the text of corpus passages: runs are published,
        those documents may not be. The chunk id and the corpus hash say what was there."""
        saved = [dict(message) for message in self.messages]
        for passage in self.passages if self.grounded else ():
            if not passage.chunk_id.startswith(DOCUMENT_PREFIX):
                for message in saved:
                    pointer = f"(teks tidak disimpan: {passage.chunk_id})"
                    message["content"] = message["content"].replace(passage.text, pointer)
        return saved

    @property
    def tool_lines(self) -> list[str]:
        clock = self.clock.lines if self.clock else ()
        found = self.calculation or self.gap
        return [*clock, *(found.lines if found else ())]


@dataclass
class Attempt:
    result: ChatResult
    text: str  # the reply without a source list of its own
    decisions: list[Decision]
    problems: list[str]


@dataclass(frozen=True)
class LayerResult:
    text: str
    trace: dict[str, Any]
    calls: list[ChatResult]
    finish_reason: str | None


def estimate_tokens(text: str) -> int:
    """An upper guess for Gemma's tokenizer, which reads digits one by one. On the 481 baseline
    prompts it was 14% above the real count on average, and never below it."""
    return sum(
        math.ceil(len(piece) / 4) if piece.isalpha() else 1 for piece in _TOKENISH.findall(text)
    )


@cache
def fingerprint() -> str:
    """A hash of everything that turns a question into a prompt and a reply into an answer. It is
    part of the cache key: answers made by older layer code are not reused."""
    package = Path(__file__).parent
    files = [
        *(p for p in sorted(package.glob("*.py")) if p.name not in NOT_IN_ANSWERS),
        *(PROMPTS_DIR / name for name in ("layer.txt", "reader.txt", "router.txt")),
        *(package.parent / f"{name}.py" for name in ("format_id", "parse_id", "reference")),
        *sorted(REFERENCE_DIR.glob("*.csv")),
    ]
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.name.encode() + b"\0")
        digest.update(path.read_text(encoding="utf-8").encode("utf-8") + b"\0")
    return digest.hexdigest()


def cut_at(text: str, stops: Sequence[str]) -> str:
    """What is before the first of these texts, for a server that does not stop there itself."""
    ends = [at for stop in stops if (at := text.find(stop)) >= 0]
    return text[: min(ends)] if ends else text


def finish_reason(result: ChatResult) -> str | None:
    return result.raw.get("done_reason") or result.raw.get("finish_reason")


@dataclass
class LayerPipeline:
    config: LayerConfig
    system_role: str = "native"
    context_tokens: int = 8192
    max_tokens: int = GENERATION.max_tokens
    retriever: Retriever | None = None
    verifier: Verifier | None = None
    gazetteer: Gazetteer = field(default_factory=Gazetteer.load)

    def __post_init__(self) -> None:
        if self.config.retrieval and self.retriever is None:
            raise ValueError(f"layer {self.config.name} needs the corpus")
        if self.config.verifier and self.verifier is None:
            raise ValueError(f"layer {self.config.name} needs a verifier")
        if self.verifier is not None:
            self.verifier = replace(self.verifier, evidence=self.config.evidence)

    def identity(self, prepared: Prepared | None = None) -> dict[str, Any]:
        """What, besides the prompt, decides the answer. Part of the prompt hash."""
        verifier = self.verifier if self.config.verifier else None
        links = {"links": [p.url for p in prepared.passages]} if prepared else {}
        return links | {
            "config": self.config.model_dump(),
            "fingerprint": fingerprint(),
            "nli": verifier.nli.name if verifier else None,
            "nli_settings": verifier.settings.model_dump() if verifier else None,
        }

    def describe(self) -> dict[str, Any]:
        """For the run manifest."""
        about = self.identity()
        about["versions"] = self.verifier.nli.versions() if about["nli"] and self.verifier else {}
        about["corpus"] = self.retriever.describe() if self.retriever else None
        return about

    # --- Before the model ---------------------------------------------------------------

    def prepare(self, asked: LayerInput, call: Caller) -> Prepared:
        prepared = Prepared(asked, [])
        if self.config.uses_tools:
            self._run_tools(prepared, call)
        prepared.messages = self._messages(prepared)
        return prepared

    def _run_tools(self, prepared: Prepared, call: Caller) -> None:
        asked = prepared.asked

        def ask_model(messages: Messages) -> str:
            prepared.router_calls.append(call(messages, ROUTER_TOKENS))
            return prepared.router_calls[-1].text

        prepared.route = found_route = route(asked.question, self.gazetteer, ask_model)
        if self.config.clock and found_route.has("time_convert"):
            prepared.clock = convert_times(asked.question, self.gazetteer)
        elif self.config.clock and found_route.has("time_now") and asked.now_utc is not None:
            prepared.clock = current_time(asked.question, asked.now_utc, self.gazetteer)
        if self.config.retrieval and (found_route.needs_sources or asked.context_docs):
            assert self.retriever is not None
            company = self.config.company_search and found_route.has("finance")
            request = self._request(asked.question) if company else None
            prepared.found = self.retriever.search(
                asked.question, asked.context_docs, self.config.top_k, request
            )
            prepared.passages = self._that_fit(asked.question, prepared.found.passages)
            prepared.grounded = True
        elif self.config.period_guard:
            chunks = [document_chunk(doc) for doc in asked.context_docs]
            prepared.passages = [Passage.of(n, chunk) for n, chunk in enumerate(chunks, start=1)]
        if self.config.period_guard and found_route.has("finance"):
            prepared.request = self._request(asked.question)
            if self.config.report_reader:
                self._read_reports(prepared, call)
            else:
                prepared.calculation = calculate(
                    asked.question, prepared.passages, prepared.request
                )
            known = prepared.calculation or prepared.gap
            prepared.grounded = prepared.grounded or known is not None

    def _request(self, question: str) -> PeriodRequest | None:
        wide = self.config.report_reader
        return read_report_request(question) if wide else read_request(question)

    def _read_reports(self, prepared: Prepared, call: Caller) -> None:
        """Layer 0.3: code reads first. What it cannot settle, the model copies out, and code works
        with the lines it can prove."""
        question, request = prepared.asked.question, prepared.request
        if request is None:
            return
        own = own_passages(question, prepared.passages)
        # Of a report in the library the search shows some passages only, and a long document may
        # not fit the prompt: then nobody can say that a figure is missing.
        documents = [p for p in prepared.passages if p.chunk_id.startswith(DOCUMENT_PREFIX)]
        whole = len(documents) == len(prepared.asked.context_docs)
        whole = whole and all(p in documents for p in own)

        def settle(more: Sequence[Stated] = ()) -> Calculation | Gap | None:
            found = work_out(question, prepared.passages, request, more)
            return found if whole or not isinstance(found, Gap) else None

        outcome = settle()
        spoken_of = any(mentions(p.text, request.metric) for p in own)
        if outcome is None and self.config.second_reader and spoken_of:
            reply = call(reader_messages(request.metric, own), READER_TOKENS)
            prepared.router_calls.append(reply)
            copied = read_copied(reply.text, request.metric, own)
            prepared.copied = (reply.text, copied)
            outcome = settle(copied.figures)
        prepared.unsettled, prepared.whole = outcome is None and spoken_of, whole
        if isinstance(outcome, Gap):
            prepared.gap = outcome
        else:
            prepared.calculation = outcome

    def _that_fit(self, question: str, passages: list[Passage]) -> list[Passage]:
        """Leave out the last passages rather than let the server cut off the instructions."""
        room = self.context_tokens - self.max_tokens - PROMPT_MARGIN - estimate_tokens(question)
        room -= estimate_tokens(layer_system_text(LayerInput("", "plain_text"), sources=["x"]))
        kept = []
        for passage in passages:
            room -= estimate_tokens(passage.prompt_text())
            if room < 0 and kept:
                break
            kept.append(passage)
        return kept

    def _messages(self, prepared: Prepared) -> Messages:
        asked = prepared.asked
        clock = prepared.clock.lines if prepared.clock else ()
        if not clock and not prepared.grounded:
            mode = "context" if asked.context_docs else "closed"
            return build_messages(asked, mode, self.system_role)
        system = layer_system_text(
            asked,
            clock=clock,
            calculation=prepared.calculation.lines if prepared.calculation else (),
            sources=[p.prompt_text() for p in prepared.passages] if prepared.grounded else None,
            gap=prepared.gap.lines if prepared.gap else (),
            # Of a report that is not all there, the other half of the sum may be missing.
            unsettled=prepared.unsettled and prepared.whole,
        )
        return chat_messages(system, asked.question, self.system_role)

    def _about_reports(self, prepared: Prepared) -> bool:
        return self.config.report_reader and prepared.request is not None

    # --- After the model ----------------------------------------------------------------

    def _review(self, prepared: Prepared, text: str) -> tuple[list[Decision], list[str]]:
        """What is wrong with an answer, in words the model can act on."""
        if self._about_reports(prepared) and prepared.request:
            outcome = prepared.calculation or prepared.gap
            problems = check_answer(text, prepared.request, outcome)
        else:
            problems = check_period(text, prepared.request, prepared.calculation)
        if not (self.config.verifier and self.verifier and prepared.passages and prepared.grounded):
            return [], problems
        verifier = replace(self.verifier, chains=self._about_reports(prepared))
        decisions = verifier.check(
            text, prepared.passages, prepared.asked.question, prepared.tool_lines
        )
        for decision in decisions:
            if decision.reason == "number":
                problems.append(
                    f"Angka ini tidak ada di sumber: {decision.detail}."
                    " Kalau ini hasil hitungan, tulis juga angka sumbernya."
                )
            elif decision.reason == "contradiction":
                problems.append(f'Kalimat ini bertentangan dengan sumbernya: "{decision.sentence}"')
        if not any(d.marks or d.citations for d in decisions) and figures(text):
            problems.append("Jawaban tidak menulis nomor sumber seperti [1].")
        return decisions, problems

    def finish(self, prepared: Prepared, call: Caller) -> LayerResult:
        attempts: list[Attempt] = []
        messages = prepared.messages
        while True:
            stops = STOP_AT_SOURCES if self.config.stop_at_sources and prepared.grounded else ()
            result = call(messages, self.max_tokens, *([stops] if stops else []))
            # The layer lists the cited sources itself; a list by the model would count as claims.
            text = cut_at(result.text, stops)
            text = _OWN_LIST.sub("", text) if prepared.grounded else text
            attempts.append(Attempt(result, text, *self._review(prepared, text)))
            if not attempts[-1].problems or len(attempts) > self.config.max_retries:
                break
            messages = with_corrections(prepared.messages, attempts[-1].problems)
        # The one with the fewest problems; of two equal ones, the corrected one.
        best = min(reversed(attempts), key=lambda a: len(a.problems))
        text, removed = self._clean(prepared, best)
        trace = self._trace(prepared, attempts, best, removed, text)
        if self._about_reports(prepared):
            own = self._in_own_words(prepared, text)
            trace |= {"own_words": own is not None}
            if own is not None:
                text = trace["final_text"] = own
        return LayerResult(
            text=text,
            trace=trace,
            calls=[*prepared.router_calls, *(a.result for a in attempts)],
            finish_reason=finish_reason(best.result),
        )

    def _in_own_words(self, prepared: Prepared, text: str) -> str | None:
        """Layer 0.3: when the finished answer still leaves out what the reports settle, the layer
        gives its own result instead. None when the answer is fine, or nothing is settled."""
        outcome = prepared.calculation or prepared.gap
        if outcome is None or prepared.request is None:
            return None
        body = text.split("\n\nSumber:")[0]  # without the list of `source_list`
        empty = body.strip() == nothing_supported(prepared.passages)
        if not empty and not check_answer(body, prepared.request, outcome):
            return None
        own = own_words(prepared.request, outcome)
        cited = [p for p in prepared.passages if p.number in cited_numbers(own)]
        if self.config.formatter and prepared.asked.channel == "plain_text":
            own = plain_text(own)
        return "\n\n".join(part for part in (own, source_list(cited)) if part)

    def _lost_its_figures(self, prepared: Prepared, attempt: Attempt, text: str) -> bool:
        """Layer 0.3: the figures of an unsettled answer were all made up and are gone. What is left
        speaks about them ("the result is negative") and says nothing true about the report."""
        if not self._about_reports(prepared) or prepared.calculation or prepared.gap:
            return False
        rejected = any(d.reason == "number" and not d.supported for d in attempt.decisions)
        return rejected and not figures(text)

    def _clean(self, prepared: Prepared, attempt: Attempt) -> tuple[str, list[str]]:
        text, removed, empty = attempt.text, [], False
        urls = [p.url for p in prepared.passages if p.url]
        checked = bool(attempt.decisions)
        if checked:
            text = drop_unsupported(text, attempt.decisions)
            empty = says_nothing(text) and not all(d.supported for d in attempt.decisions)
            empty = empty or self._lost_its_figures(prepared, attempt, text)
            if empty:
                text = nothing_supported(prepared.passages)
            text, removed = strip_unknown_urls(text, urls)
        cited: list[Passage] = []
        if prepared.grounded:
            numbers = cited_numbers(text)
            if not (numbers or cited_numbers(attempt.text)) and not empty:
                # No marks in the text, but the list the model wrote itself names its sources.
                numbers = cited_numbers(attempt.result.text)
            cited = [p for p in prepared.passages if p.number in numbers]
            text = keep_citations(text, {p.number for p in cited})
        if self.config.formatter and prepared.asked.channel == "plain_text":
            text = plain_text(text)
        # A web answer gets its links too: a number without a link cannot be checked by a reader.
        return "\n\n".join(part for part in (text, source_list(cited)) if part), removed

    def _trace(
        self,
        prepared: Prepared,
        attempts: Sequence[Attempt],
        best: Attempt,
        removed: list[str],
        text: str,
    ) -> dict[str, Any]:
        tools = []
        if prepared.clock:
            output = "\n".join(prepared.clock.lines)
            tools.append({"tool": "clock", "input": prepared.clock.inputs, "output": output})
        if prepared.found:
            tools.append(
                {
                    "tool": "search",
                    "input": {"query": prepared.asked.question, "k": self.config.top_k},
                    "output": f"{len(prepared.found.passages)} passages ({prepared.found.mode})",
                }
            )
        if prepared.calculation:
            asked = prepared.calculation.request
            about = {"metric": asked.metric, "period": "-".join(map(str, asked.period))}
            about["base"] = "-".join(map(str, asked.base)) if asked.base else None
            output = "\n".join(prepared.calculation.lines)
            tools.append({"tool": "calculator", "input": about, "output": output})
        if prepared.gap:
            output = "\n".join(prepared.gap.lines)
            about = {"asked": asked_for(prepared.gap.request)}
            tools.append({"tool": "report_check", "input": about, "output": output})
        if prepared.copied:
            tools.append(second_reading(prepared))
        return {
            "layer": self.config.name,
            "intents": list(prepared.route.intents) if prepared.route else [],
            "routed_by": prepared.route.decided_by if prepared.route else None,
            "tools": tools,
            "retrieved": prepared.found.trace() if prepared.found else [],
            "in_prompt": [p.number for p in prepared.passages] if prepared.grounded else [],
            # What `no_fabricated_url` compares the links of the answer with; null without search.
            "retrieved_urls": (
                list(dict.fromkeys(p.url for p in prepared.passages if p.url))
                if self.config.retrieval
                else None
            ),
            "attempts": [
                {
                    "output": a.result.text,
                    "problems": a.problems,
                    "decisions": [d.trace() for d in a.decisions],
                }
                for a in attempts
            ],
            "used_attempt": next(i for i, a in enumerate(attempts, 1) if a is best),
            "retries": len(attempts) - 1,
            "unresolved": best.problems,
            "removed_urls": removed,
            "final_text": text,
        }

    def answer(self, asked: LayerInput, call: Caller) -> LayerResult:
        return self.finish(self.prepare(asked, call), call)


def second_reading(prepared: Prepared) -> dict[str, Any]:
    """The second reader in the trace. Its reply quotes the reports, so it is kept only when those
    are the question's own documents: runs are published, the library's texts may not be."""
    assert prepared.copied is not None and prepared.request is not None
    reply, copied = prepared.copied
    read = own_passages(prepared.asked.question, prepared.passages)
    own = all(p.chunk_id.startswith(DOCUMENT_PREFIX) for p in read)
    figures_found = [
        f"{'-'.join(map(str, f.period))}: {f.value} [{f.source}]" for f in copied.figures
    ]
    return {
        "tool": "second_reader",
        "input": {"metric": prepared.request.metric, "refused": list(copied.refused)},
        "output": "\n".join(figures_found),
        "reply": reply if own else None,
    }


def with_corrections(messages: Messages, problems: Sequence[str]) -> Messages:
    """The same prompt, with what was wrong the first time after the question."""
    note = "\n".join(["Jawaban sebelumnya ditolak:", *(f"- {p}" for p in dict.fromkeys(problems))])
    last = messages[-1]
    content = f"{last['content']}\n\n{note}\nTulis ulang jawabannya dengan benar."
    return [*messages[:-1], {**last, "content": content}]


def nothing_supported(passages: Sequence[Passage]) -> str:
    text = "Maaf, saya tidak menemukan jawaban yang didukung oleh sumber resmi yang tersedia."
    where = passages[0].publisher if passages else None
    return f"{text} Silakan cek langsung ke {where}." if where else text


def build_pipeline(
    config: LayerConfig,
    system: SystemConfig,
    *,
    corpus_dir: Path = CORPUS_DIR,
    retrieval_file: Path = RETRIEVAL_FILE,
    verifier_file: Path = VERIFIER_FILE,
    without_corpus: bool = False,
    numbers_only: bool = False,
) -> LayerPipeline:
    """Load what the setup needs and nothing else. The mock system, whose answers are test data,
    runs without the NLI model.

    Raises `CorpusNotBuilt` without passages and `NliError` without the optional packages. A caller
    that can do without says so with `without_corpus` or `numbers_only`.
    """
    retriever = verifier = None
    if config.retrieval:
        search = load_retrieval_config(retrieval_file)
        retriever = (
            Retriever.empty(search) if without_corpus else Retriever.load(corpus_dir, search)
        )
    if config.verifier:
        settings = load_nli_settings(verifier_file)
        stand_in = numbers_only or system.adapter == "mock"
        verifier = Verifier(NumbersOnly() if stand_in else TransformersNli(settings), settings)
    return LayerPipeline(
        config=config,
        system_role=system.system_role,
        context_tokens=system.context_tokens,
        retriever=retriever,
        verifier=verifier,
    )
