"""`indoground answer`: one question through the grounding layer (SPEC 11)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated, Any

import typer

from indoground.config import GENERATION, load_system_config
from indoground.corpus.build import CorpusNotBuilt
from indoground.layer.config import load_layer_config
from indoground.layer.pipeline import LayerInput, LayerPipeline, Messages, build_pipeline
from indoground.layer.verifier import NliError
from indoground.models import build_model
from indoground.models.base import ChatResult, ModelError
from indoground.paths import CORPUS_DIR, ITEMS_DIR, LAYERS_DIR
from indoground.prompting import CHANNEL_LINES
from indoground.runner import load_items

LayerOption = Annotated[
    Path | None, typer.Option("--layer", help="Layer config YAML, for example full.yaml.")
]
CorpusDirOption = Annotated[Path, typer.Option("--corpus-dir", help="Folder with the passages.")]


def _fail(message: str) -> typer.Exit:
    typer.echo(f"error: {message}", err=True)
    return typer.Exit(code=1)


def parse_now(text: str | None) -> dt.datetime:
    if text is None:
        return dt.datetime.now(dt.UTC).replace(microsecond=0)
    try:
        moment = dt.datetime.fromisoformat(text)
    except ValueError as exc:
        raise typer.BadParameter(f"not a time: {text!r}", param_hint="--now") from exc
    if moment.tzinfo is None:
        raise typer.BadParameter(
            "needs a time zone, for example 2026-12-16T08:30:00Z", param_hint="--now"
        )
    return moment.astimezone(dt.UTC)


def _pipeline(layer: Path, system: Any, corpus_dir: Path) -> LayerPipeline:
    """The layer, with less when a part is missing here. Each gap is said out loud."""
    config = load_layer_config(layer)
    options: dict[str, Any] = {}
    while True:
        try:
            return build_pipeline(config, system, corpus_dir=corpus_dir, **options)
        except CorpusNotBuilt as exc:
            options["without_corpus"] = True
            typer.echo(f"note: no official sources to search ({exc})", err=True)
        except NliError as exc:
            options["numbers_only"] = True
            typer.echo(f"note: only figures are checked against the sources ({exc})", err=True)


def trace_lines(trace: dict[str, Any]) -> Iterator[str]:
    """The trace of one answer, step by step."""
    intents = ", ".join(trace["intents"]) or "-"
    yield f"Router: {intents}" + (f" (by {trace['routed_by']})" if trace["routed_by"] else "")
    for call in trace["tools"]:
        about = ", ".join(f"{k}={v}" for k, v in call["input"].items() if v is not None)
        yield f"Tool {call['tool']}: {about}"
        yield from (f"  {line}" for line in call["output"].splitlines())
    for hit in trace["retrieved"]:
        used = "" if hit["number"] in trace["in_prompt"] else " (left out: no room)"
        score = "given " if hit["score"] is None else f"{hit['score']:.4f}"
        yield f"  [{hit['number']}] {score} {hit['chunk_id']} {hit['url'] or '-'}{used}"
    for number, attempt in enumerate(trace["attempts"], start=1):
        yield f"Attempt {number}: {attempt['output'].strip()}"
        for decision in attempt["decisions"]:
            verdict = "ok" if decision["supported"] else f"rejected ({decision['reason']})"
            marks = "".join(f"[{n}]" for n in decision["citations"]) or "no source"
            yield f"  {verdict}, {marks}: {decision['sentence']}"
        yield from (f"  problem: {problem}" for problem in attempt["problems"])
    if trace["removed_urls"]:
        yield f"Links removed: {', '.join(trace['removed_urls'])}"
    yield f"Used attempt {trace['used_attempt']} of {len(trace['attempts'])}"


def answer(
    question: Annotated[str, typer.Argument(help="The question, in Indonesian.")],
    system: Annotated[Path, typer.Option("--system", help="System config YAML.")],
    layer: LayerOption = None,
    now: Annotated[
        str | None, typer.Option("--now", help="Server time, ISO 8601 with a zone. Default: now.")
    ] = None,
    channel: Annotated[str, typer.Option("--channel", help="web or plain_text.")] = "web",
    trace: Annotated[bool, typer.Option("--trace", help="Also print every step.")] = False,
    corpus_dir: CorpusDirOption = CORPUS_DIR,
) -> None:
    """Answer one question with the grounding layer."""
    if channel not in CHANNEL_LINES:
        raise typer.BadParameter(f"choose from {', '.join(CHANNEL_LINES)}", param_hint="--channel")
    asked = LayerInput(question=question, channel=channel, now_utc=parse_now(now))
    try:
        config = load_system_config(system)
        model = build_model(config, load_items(ITEMS_DIR))
        pipeline = _pipeline(layer or LAYERS_DIR / "full.yaml", config, corpus_dir)

        def call(messages: Messages, max_tokens: int) -> ChatResult:
            return model.chat(
                messages,
                temperature=GENERATION.temperature,
                max_tokens=max_tokens,
                seed=GENERATION.seed,
                timeout_s=config.timeout_s,
            )

        result = pipeline.answer(asked, call)
    except (OSError, ValueError, ModelError) as exc:
        raise _fail(str(exc)) from exc
    typer.echo(result.text)
    if trace:
        typer.echo("\nTrace")
        for line in trace_lines(result.trace):
            typer.echo(line)
