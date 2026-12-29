"""`indoground answer`: one question through the grounding layer (SPEC 11)."""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Annotated, Any

import typer

from indoground.config import GENERATION, load_system_config
from indoground.corpus.build import CorpusNotBuilt
from indoground.layer.config import load_layer_config
from indoground.layer.pipeline import LayerInput, LayerPipeline, Messages, build_pipeline
from indoground.layer.replay import ReplayReport, replay_one, report_lines, try_wrong_figures
from indoground.layer.trial import run_trial, trial_lines
from indoground.layer.verifier import NliError
from indoground.models import build_model
from indoground.models.base import ChatResult, ModelError
from indoground.paths import CORPUS_DIR, ITEMS_DIR, LAYERS_DIR
from indoground.prompting import CHANNEL_LINES
from indoground.runner import load_items
from indoground.runstore import GENERATIONS_FILE, read_generations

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

        def call(messages: Messages, max_tokens: int, stop: Sequence[str] = ()) -> ChatResult:
            return model.chat(
                messages,
                temperature=GENERATION.temperature,
                max_tokens=max_tokens,
                seed=GENERATION.seed,
                timeout_s=config.timeout_s,
                **({"stop": list(stop)} if stop else {}),
            )

        result = pipeline.answer(asked, call)
    except (OSError, ValueError, ModelError) as exc:
        raise _fail(str(exc)) from exc
    typer.echo(result.text)
    if trace:
        typer.echo("\nTrace")
        for line in trace_lines(result.trace):
            typer.echo(line)


def verifier_trial(
    system: Annotated[Path, typer.Option("--system", help="System config YAML.")],
    layer: Annotated[
        Path, typer.Option("--layer", help="A setup with search and the verifier.")
    ] = LAYERS_DIR / "full.yaml",
    max_rejected: Annotated[
        int, typer.Option("--max-rejected", min=0, help="Fail above this many false alarms.")
    ] = 2,
    out: Annotated[Path | None, typer.Option("--out", help="JSON file with every score.")] = None,
    corpus_dir: CorpusDirOption = CORPUS_DIR,
) -> None:
    """Give the sentence checker facts known to be true, and fail if it rejects too many."""
    try:
        pipeline = build_pipeline(
            load_layer_config(layer), load_system_config(system), corpus_dir=corpus_dir
        )
        trial = run_trial(pipeline, load_items(ITEMS_DIR))
    except (OSError, ValueError, NliError) as exc:
        raise _fail(str(exc)) from exc
    for line in trial_lines(trial):
        typer.echo(line)
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(trial.as_dict(), indent=1, ensure_ascii=False)
        out.write_text(text + "\n", encoding="utf-8", newline="\n")
    if not trial.kept:
        raise _fail("no sentence was tested")
    if len(trial.rejected) > max_rejected:
        raise _fail(f"{len(trial.rejected)} true sentences rejected; at most {max_rejected} may be")
    if not trial.caught:
        typer.echo("WARNING: the checker caught none of the made-up contradictions.")


def layer_replay(
    runs: Annotated[list[Path], typer.Argument(help="Folders of layer runs.")],
    system: Annotated[Path, typer.Option("--system", help="System config YAML of the runs.")],
    layer: Annotated[Path, typer.Option("--layer", help="The setup to try.")],
    wrong_figures: Annotated[
        bool, typer.Option("--wrong-figures", help="Also try sentences with a wrong figure.")
    ] = False,
    items: Annotated[Path, typer.Option("--items", help="Folder with the items.")] = ITEMS_DIR,
    out: Annotated[Path | None, typer.Option("--out", help="JSON file with every answer.")] = None,
    corpus_dir: CorpusDirOption = CORPUS_DIR,
) -> None:
    """Run saved answers through a layer setup again, without a model."""
    try:
        config = load_layer_config(layer)
        pipeline = build_pipeline(
            config, load_system_config(system), corpus_dir=corpus_dir, numbers_only=True
        )
        by_id = {item.id: item for item in load_items(items)}
        reports = {}
        for run in runs:
            if not (run / GENERATIONS_FILE).is_file():
                raise ValueError(f"no run in {run}")
            saved = list(read_generations(run / GENERATIONS_FILE))
            pairs = [(by_id[g.item_id], g) for g in saved if g.error is None]
            answers = [replay_one(pipeline, *pair) for pair in pairs]
            wrong = try_wrong_figures(pipeline, pairs) if wrong_figures else None
            reports[run.name] = ReplayReport(config.name, answers, wrong)
    except (OSError, ValueError, KeyError) as exc:
        raise _fail(str(exc)) from exc
    for name, report in reports.items():
        typer.echo(f"{name}")
        for line in report_lines(report):
            typer.echo(f"  {line}")
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        about = {name: report.as_dict() for name, report in reports.items()}
        out.write_text(
            json.dumps(about, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
        )
