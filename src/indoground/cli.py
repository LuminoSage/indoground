"""Command line interface for IndoGround.

Subcommands that have not landed yet (see docs/BUILD_PLAN.md) are stubs: a stub accepts any
arguments, prints "not implemented yet" and exits with code 2, so scripts fail loudly.
"""

from __future__ import annotations

import datetime as dt
import sys
import zipfile
from collections import Counter
from collections.abc import Callable
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer
from dotenv import load_dotenv

from indoground import __version__
from indoground.allowlist import Allowlist
from indoground.compare import company_groups
from indoground.config import load_system_config
from indoground.corpus.cli import corpus_app
from indoground.extract import (
    EXTRACTION_SCHEMA,
    EXTRACTOR_EFFORT,
    EXTRACTOR_MODEL,
    Extractor,
    gazetteer_places,
)
from indoground.io import JsonlError
from indoground.itemstore import (
    ItemStoreError,
    compute_stats,
    import_seed,
    load_all,
    replace_generated,
)
from indoground.judge import JUDGE_EFFORT, JUDGE_MODEL, JUDGE_SCHEMA, Judge
from indoground.label_cli import label_app
from indoground.layer.cli import CorpusDirOption, LayerOption, answer, layer_replay, verifier_trial
from indoground.layer.config import load_layer_config
from indoground.layer.pipeline import build_pipeline
from indoground.layer.verifier import NliError
from indoground.llmcache import JsonlCache
from indoground.models import build_model
from indoground.models.anthropic import AnthropicModel, SpendGuard, SpendLimitReached
from indoground.models.kaggle import KaggleModel, missing_variables
from indoground.paths import (
    ALLOWLIST_FILE,
    CORPUS_DIR,
    ENV_FILE,
    EXTRACT_CACHE_FILE,
    GENERATION_CACHE_DIR,
    HELDOUT_DIR,
    ITEMS_DIR,
    JUDGE_CACHE_FILE,
    RUNS_DIR,
    SEED_FILE,
    URL_DECISIONS_FILE,
    URL_STATUS_FILE,
)
from indoground.publish import publish_run
from indoground.reference import Gazetteer
from indoground.report import ReportError, load_run, write_report
from indoground.runner import (
    RunRequest,
    check_serving,
    load_items,
    run_generation,
    summarize,
)
from indoground.runstore import (
    GENERATIONS_FILE,
    SCORES_FILE,
    RunStoreError,
    locate_run,
    pack_run,
    read_generations,
    resolve_run_id,
    unpack_run,
    write_latest,
)
from indoground.sanity import run_sanity
from indoground.schema import CATEGORIES, Generation
from indoground.scoring import Scorer, score_run
from indoground.urls import (
    UrlChecker,
    UrlStatusCache,
    check_urls,
    load_decisions,
    run_urls,
    settle,
)
from indoground.validate import validate_path

app = typer.Typer(
    name="indoground",
    help="Open benchmark and grounding layer for Indonesian LLM assistants.",
    no_args_is_help=True,
    add_completion=False,
)

NOT_IMPLEMENTED_EXIT_CODE = 2
# Safety net for one `score` run, shared by the extractor and the judge. At Haiku 5.5 input
# prices, 2M input tokens is about USD 0.20; raise either limit on the command line.
DEFAULT_MAX_CALLS = 1000
DEFAULT_MAX_INPUT_TOKENS = 2_000_000

# --- data -----------------------------------------------------------------------------------

data_app = typer.Typer(
    help="Validate, import, generate and summarize benchmark items.",
    no_args_is_help=True,
)
app.add_typer(data_app, name="data")

ItemsOption = Annotated[Path, typer.Option("--items", help="Items folder or a single JSONL file.")]


@data_app.command("validate")
def data_validate(
    items: ItemsOption = ITEMS_DIR,
    allowlist: Annotated[
        Path, typer.Option("--allowlist", help="Allowed source domains.")
    ] = ALLOWLIST_FILE,
    strict: Annotated[
        bool, typer.Option("--strict", help="Also fail on drafts older than 14 days.")
    ] = False,
) -> None:
    """Check every item against the integrity rules (SPEC 3.5)."""
    if not items.exists():
        typer.echo(f"not found: {items}", err=True)
        raise typer.Exit(code=1)
    report = validate_path(items, Allowlist.load(allowlist), strict=strict)
    for issue in report.issues:
        typer.echo(f"ERROR  {issue}")
    count = len(report.items)
    if report.ok:
        typer.echo(f"OK: {count} items, no problems.")
        return
    rules = Counter(issue.rule for issue in report.issues)
    summary = ", ".join(f"{rule} {n}" for rule, n in sorted(rules.items()))
    typer.echo(f"FAILED: {len(report.issues)} problems in {count} parsed items ({summary}).")
    raise typer.Exit(code=1)


@data_app.command("stats")
def data_stats(items: ItemsOption = ITEMS_DIR) -> None:
    """Count items by category, status, method, channel, generator and tag."""
    every = [item for category in load_all(items).values() for item in category]
    stats = compute_stats(every)
    typer.echo(f"Items: {stats.total}")
    sections: list[tuple[str, Counter]] = [
        ("Category", stats.by_category),
        ("Status", stats.by_status),
        ("Method", stats.by_method),
        (
            "Category x method",
            Counter({f"{c} / {m}": n for (c, m), n in stats.by_category_method.items()}),
        ),
        ("Channel", stats.by_channel),
        ("Generator", stats.by_generator),
        ("Tag", stats.by_tag),
    ]
    for title, counter in sections:
        typer.echo(f"\n{title}")
        for key, n in sorted(counter.items(), key=lambda kv: (-kv[1], str(kv[0]))):
            typer.echo(f"  {key:<34} {n:>4}")


@data_app.command("import-seed")
def data_import_seed(
    seed: Annotated[Path, typer.Option("--seed", help="Seed JSONL file.")] = SEED_FILE,
    items: Annotated[Path, typer.Option("--items", help="Items folder.")] = ITEMS_DIR,
) -> None:
    """Copy seed items into the category files. Items already present are never overwritten."""
    try:
        report = import_seed(seed, items, today=dt.date.today())
    except (JsonlError, ItemStoreError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"Added {len(report.added)}: {', '.join(report.added) or '-'}")
    typer.echo(f"Skipped {len(report.skipped)} already present: {', '.join(report.skipped) or '-'}")


@data_app.command("generate")
def data_generate(
    category: Annotated[
        list[str] | None,
        typer.Option("--category", help="Generator to run (repeatable): waktu, format, periode."),
    ] = None,
    items: Annotated[Path, typer.Option("--items", help="Items folder.")] = ITEMS_DIR,
) -> None:
    """Regenerate computed and synthetic items. Only items made by that generator are replaced."""
    from indoground.gen import GENERATORS

    selected = category or list(GENERATORS)
    unknown = [name for name in selected if name not in GENERATORS]
    if unknown:
        typer.echo(
            f"unknown generator: {', '.join(unknown)}; choose from {', '.join(GENERATORS)}",
            err=True,
        )
        raise typer.Exit(code=2)
    for name in selected:
        module, generate = GENERATORS[name]
        try:
            report = replace_generated(items, module, generate())
        except (JsonlError, ItemStoreError) as exc:
            typer.echo(f"error: {exc}", err=True)
            raise typer.Exit(code=1) from exc
        typer.echo(f"{module}: wrote {report.written}, replaced {report.removed}")


@data_app.command("heldout")
def data_heldout(
    out: Annotated[Path, typer.Option("--out", help="Folder to write to.")] = HELDOUT_DIR,
) -> None:
    """Write the held-out questions and their checksums. They stay apart from `data/items`."""
    from indoground.gen.heldout import GENERATOR, generate, write_checksums

    out.mkdir(parents=True, exist_ok=True)
    report = replace_generated(out, GENERATOR, generate())
    write_checksums(out)
    typer.echo(f"{GENERATOR}: wrote {report.written}, replaced {report.removed} in {out}")


# --- gen ------------------------------------------------------------------------------------

MODES = ("closed", "context", "layer")


@app.command("gen")
def gen(
    system: Annotated[Path, typer.Option("--system", help="System config YAML.")],
    mode: Annotated[str, typer.Option("--mode", help="closed, context or layer.")],
    layer: LayerOption = None,
    items: Annotated[Path, typer.Option("--items", help="Items folder or JSONL file.")] = ITEMS_DIR,
    category: Annotated[str | None, typer.Option("--category", help="Only this category.")] = None,
    limit: Annotated[int | None, typer.Option("--limit", min=1, help="First N items.")] = None,
    per_category: Annotated[
        int | None, typer.Option("--per-category", min=1, help="First N items of each category.")
    ] = None,
    run_id: Annotated[
        str | None, typer.Option("--run-id", help="Resume this run (or `latest`).")
    ] = None,
    force: Annotated[
        bool, typer.Option("--force", help="Call the model even when a cached output exists.")
    ] = False,
    concurrency: Annotated[int, typer.Option("--concurrency", min=1)] = 1,
    runs_dir: Annotated[
        Path, typer.Option("--runs-dir", help="Where runs are written.")
    ] = RUNS_DIR,
    cache_dir: Annotated[
        Path, typer.Option("--cache-dir", help="Generation cache folder.")
    ] = GENERATION_CACHE_DIR,
    corpus_dir: CorpusDirOption = CORPUS_DIR,
) -> None:
    """Generate model outputs for one system and mode (SPEC 7)."""
    if mode not in MODES:
        typer.echo(f"unknown mode {mode!r}; choose from {', '.join(MODES)}", err=True)
        raise typer.Exit(code=2)
    if (mode == "layer") != (layer is not None):
        typer.echo(
            "--mode layer needs --layer, for example --layer configs/layer/full.yaml"
            if layer is None
            else f"--layer only goes with --mode layer, not {mode}",
            err=True,
        )
        raise typer.Exit(code=2)
    try:
        config = load_system_config(system)
        every_item = load_items(items)
        model = build_model(config, every_item)
        pipeline = None
        if layer is not None:
            pipeline = build_pipeline(load_layer_config(layer), config, corpus_dir=corpus_dir)
        request = RunRequest(
            system=config,
            mode=mode,
            items_path=items,
            runs_dir=runs_dir,
            cache_dir=cache_dir,
            category=category,
            limit=limit,
            per_category=per_category,
            run_id=run_id,
            force=force,
            concurrency=concurrency,
            layer=pipeline,
        )
        result = run_generation(request, model, items=every_item)
    except (OSError, ValueError, NliError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(summarize(result))
    typer.echo(f"Output: {result.run_dir}")
    for line in result.errors[:10]:
        typer.echo(f"  error {line}")
    if len(result.errors) > 10:
        typer.echo(f"  ... and {len(result.errors) - 10} more (see log.txt)")


app.command("answer")(answer)
app.command("verifier-trial")(verifier_trial)
app.command("layer-replay")(layer_replay)


# --- sanity ---------------------------------------------------------------------------------


@app.command("sanity")
def sanity(
    system: Annotated[Path, typer.Option("--system", help="System config YAML.")],
    items: ItemsOption = ITEMS_DIR,
) -> None:
    """Print one answer per category to catch a broken setup before a full run (SPEC 14.3)."""
    try:
        config = load_system_config(system)
        every_item = load_items(items)
        model = build_model(config, every_item)
        serving = check_serving(config, model)
    except (OSError, ValueError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"System {config.system_id}: {config.model}")
    typer.echo(f"  server: {serving.server_version or '-'}")
    typer.echo(f"  model file sha256: {serving.model_file_sha256 or '-'}")
    total = failed = warned = 0
    for result in run_sanity(config, model, every_item):
        total += 1
        failed += bool(result.failures)
        warned += bool(result.warnings)
        typer.echo(
            f"\n[{result.category}] {result.item_id} ({result.mode}, "
            f"{(result.latency_ms or 0) / 1000:.1f} s, {result.tokens_out or 0} tokens)"
        )
        typer.echo(f"Q: {result.question}")
        typer.echo(f"A: {result.answer.strip() or '-'}")
        for problem in result.failures:
            typer.echo(f"FAIL: {problem}")
        for problem in result.warnings:
            typer.echo(f"WARN: {problem}")
    typer.echo(f"\nSanity: {total} prompts, {failed} failed, {warned} with warnings")
    if failed or not total:
        raise typer.Exit(code=1)


# --- runs -----------------------------------------------------------------------------------

runs_app = typer.Typer(help="Pack and unpack runs.", no_args_is_help=True)
app.add_typer(runs_app, name="runs")


@runs_app.command("pack")
def runs_pack(
    run_id: Annotated[str, typer.Argument(help="Run id or `latest`.")],
    out: Annotated[Path | None, typer.Option("--out", help="Zip file to write.")] = None,
    runs_dir: Annotated[Path, typer.Option("--runs-dir")] = RUNS_DIR,
) -> None:
    """Zip runs/<run_id>/ to move it between Kaggle and the laptop."""
    try:
        resolved = resolve_run_id(runs_dir, run_id)
        path = pack_run(runs_dir, resolved, out)
    except RunStoreError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"Packed {resolved} -> {path}")


@runs_app.command("same")
def runs_same(
    run: Annotated[str, typer.Argument(help="Run id, run folder or `latest`.")],
    others: Annotated[list[str], typer.Argument(help="Runs to compare its answers with.")],
    runs_dir: Annotated[Path, typer.Option("--runs-dir")] = RUNS_DIR,
) -> None:
    """Count the items that got word for word the same answer in earlier runs.

    A repeated run at temperature 0 should give the same answers. Many differences mean that
    something else changed: the model file, its server or the prompts.
    """
    try:
        answers = {g.item_id: g.output_text for g in _generations(runs_dir, run)}
        earlier = {g.item_id: g.output_text for o in others for g in _generations(runs_dir, o)}
    except (RunStoreError, OSError, ValueError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    shared = sorted(answers.keys() & earlier.keys())
    changed = [i for i in shared if answers[i] != earlier[i]]
    typer.echo(f"Same answer: {len(shared) - len(changed)} of {len(shared)} shared items")
    if changed:
        typer.echo(f"Different: {' '.join(changed)}")


@runs_app.command("unpack")
def runs_unpack(
    archive: Annotated[Path, typer.Argument(help="Zip made by `runs pack`.")],
    runs_dir: Annotated[Path, typer.Option("--runs-dir")] = RUNS_DIR,
    force: Annotated[bool, typer.Option("--force", help="Replace an existing run.")] = False,
) -> None:
    """Extract a packed run into runs/ and point runs/LATEST at it."""
    try:
        run_id = unpack_run(archive, runs_dir, force=force)
    except (RunStoreError, OSError, zipfile.BadZipFile) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    write_latest(runs_dir, run_id)
    typer.echo(f"Unpacked {run_id} -> {runs_dir / run_id}")


@runs_app.command("publish")
def runs_publish(
    runs: Annotated[list[str], typer.Argument(help="Run ids, run folders or `latest`.")],
    out: Annotated[Path, typer.Option("--out", help="Folder in results/, one per version.")],
    runs_dir: Annotated[Path, typer.Option("--runs-dir")] = RUNS_DIR,
    corpus_dir: CorpusDirOption = CORPUS_DIR,
) -> None:
    """Copy scored runs to results/, without document text that a model copied into an answer."""
    try:
        for reference in runs:
            folder, run_id = locate_run(runs_dir, reference)
            published = publish_run(folder / run_id, out, corpus_dir)
            typer.echo(f"Published {run_id} -> {published.folder}")
            if published.cleaned:
                typer.echo(f"  copied document text removed: {' '.join(published.cleaned)}")
    except (RunStoreError, OSError, ValueError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1) from exc


# --- score ----------------------------------------------------------------------------------

RunsDirOption = Annotated[Path, typer.Option("--runs-dir", help="Where runs live.")]


class Provider(StrEnum):
    """Where the extractor and the judge are called. The models are the same."""

    anthropic = "anthropic"
    kaggle = "kaggle"


def _generations(runs_dir: Path, reference: str) -> list[Generation]:
    folder, run_id = locate_run(runs_dir, reference)
    return read_generations(folder / run_id / GENERATIONS_FILE)


@app.command("score")
def score(
    run: Annotated[str, typer.Option("--run", help="Run id, run folder or `latest`.")],
    items: ItemsOption = ITEMS_DIR,
    no_llm: Annotated[
        bool,
        typer.Option("--no-llm", help="Regex only: never call the extractor or the judge."),
    ] = False,
    extractor_model: Annotated[
        str, typer.Option("--extractor-model", help="Model for the LLM extractor.")
    ] = EXTRACTOR_MODEL,
    judge_model: Annotated[
        str, typer.Option("--judge-model", help="Model for the facts judge.")
    ] = JUDGE_MODEL,
    provider: Annotated[
        Provider,
        typer.Option(
            "--provider",
            help="anthropic: API key or sign-in. kaggle: free quota, only in a Kaggle "
            "benchmark task notebook.",
        ),
    ] = Provider.anthropic,
    max_calls: Annotated[
        int, typer.Option("--max-calls", min=0, help="Stop after this many LLM calls.")
    ] = DEFAULT_MAX_CALLS,
    max_input_tokens: Annotated[
        int,
        typer.Option("--max-input-tokens", min=0, help="Stop after this many LLM input tokens."),
    ] = DEFAULT_MAX_INPUT_TOKENS,
    runs_dir: RunsDirOption = RUNS_DIR,
    allowlist: Annotated[Path, typer.Option("--allowlist")] = ALLOWLIST_FILE,
    extract_cache: Annotated[Path, typer.Option("--extract-cache")] = EXTRACT_CACHE_FILE,
    judge_cache: Annotated[Path, typer.Option("--judge-cache")] = JUDGE_CACHE_FILE,
    url_status: Annotated[Path, typer.Option("--url-status")] = URL_STATUS_FILE,
    url_decisions: Annotated[
        Path, typer.Option("--url-decisions", help="Links settled by hand.")
    ] = URL_DECISIONS_FILE,
) -> None:
    """Score a run's generations (SPEC 8-10) and write runs/<id>/scores.jsonl."""
    try:
        runs_dir, run_id = locate_run(runs_dir, run)
        every_item = {item.id: item for item in load_items(items)}
        decisions = load_decisions(url_decisions)
    except (RunStoreError, OSError, ValueError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    allowed = Allowlist.load(allowlist)
    guard = SpendGuard(max_calls=max_calls, max_input_tokens=max_input_tokens)
    extractor_llm = judge_llm = None
    if not no_llm:
        model_class = AnthropicModel
        if provider is Provider.kaggle:
            model_class = KaggleModel
            if missing := missing_variables():
                typer.echo(
                    f"error: {' and '.join(missing)} not set. --provider kaggle works only in a "
                    "notebook made at kaggle.com/benchmarks/tasks/new",
                    err=True,
                )
                raise typer.Exit(code=1)
        try:
            extractor_llm = model_class(
                "extractor",
                extractor_model,
                guard=guard,
                effort=EXTRACTOR_EFFORT,
                output_schema=EXTRACTION_SCHEMA,
            )
            judge_llm = model_class(
                "judge", judge_model, guard=guard, effort=JUDGE_EFFORT, output_schema=JUDGE_SCHEMA
            )
        except ValueError as exc:
            typer.echo(f"error: {exc}", err=True)
            raise typer.Exit(code=1) from exc
    extractor = Extractor(
        extractor_llm,
        publishers=allowed.publisher_map(),
        cache=JsonlCache(extract_cache),
        place_names=gazetteer_places(Gazetteer.load()),
    )
    judge = Judge(judge_llm, cache=JsonlCache(judge_cache))
    scorer = Scorer(
        extractor=extractor,
        judge=judge,
        url_status=settle(UrlStatusCache(url_status).verdicts(), decisions),
        allowed_domains=list(allowed.patterns),
    )
    try:
        scores, summary = score_run(runs_dir / run_id, every_item, scorer)
    except SpendLimitReached as exc:
        typer.echo(f"stopped: {exc}. Nothing was written; raise the limit and run again.", err=True)
        raise typer.Exit(code=1) from exc
    except (OSError, ValueError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    typer.echo(f"Run {run_id}: {summary.scored} scored, {summary.incomplete} incomplete")
    for category in CATEGORIES:
        values = [s.score for s in scores if s.category == category and s.score is not None]
        if values:
            typer.echo(f"  {category:<8} {sum(values) / len(values):6.1%}  ({len(values)} items)")
    for reason, count in sorted(summary.reasons.items()):
        typer.echo(f"  incomplete: {reason} {count}")
    if summary.skipped:
        typer.echo(f"  skipped (item no longer exists): {', '.join(summary.skipped)}")
    typer.echo(
        f"LLM: extractor {extractor.calls} calls, {extractor.cache_hits} cached; "
        f"judge {judge.calls} calls, {judge.cache_hits} cached"
        + (" (off: --no-llm)" if no_llm else "")
    )
    if isinstance(extractor_llm, KaggleModel) and isinstance(judge_llm, KaggleModel):
        spent = extractor_llm.cost_usd + judge_llm.cost_usd
        typer.echo(f"Kaggle AI quota used: ${spent:.4f}")
    typer.echo(f"Output: {runs_dir / run_id / SCORES_FILE}")


# --- report ---------------------------------------------------------------------------------


@app.command("report", context_settings={"allow_extra_args": True, "ignore_unknown_options": False})
def report(
    ctx: typer.Context,
    runs: Annotated[
        list[str],
        typer.Option("--runs", help="Run ids, run folders or `latest`; list them after --runs."),
    ],
    out: Annotated[Path, typer.Option("--out", help="Folder for the report files.")],
    compare: Annotated[
        str | None,
        typer.Option(
            "--compare", help="A layer setup, such as `base`: show each system's change from it."
        ),
    ] = None,
    items: ItemsOption = ITEMS_DIR,
    runs_dir: RunsDirOption = RUNS_DIR,
) -> None:
    """Write summary.json, report.md and items.csv for one or more scored runs (SPEC 13)."""
    references = [*runs, *ctx.args]
    try:
        loaded = []
        for reference in references:
            folder, run_id = locate_run(runs_dir, reference)
            loaded.append(load_run(folder, run_id))
        groups = company_groups(load_items(items)) if compare else None
        paths = write_report(loaded, out, compare=compare, groups=groups)
    except (RunStoreError, ReportError, OSError, ValueError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"Report for {len(loaded)} run(s): " + ", ".join(str(p) for p in paths))


# --- urls -----------------------------------------------------------------------------------

urls_app = typer.Typer(help="Check URLs cited in a run's outputs.", no_args_is_help=True)
app.add_typer(urls_app, name="urls")


@urls_app.command("check")
def urls_check(
    run: Annotated[str, typer.Option("--run", help="Run id, run folder or `latest`.")],
    force: Annotated[bool, typer.Option("--force", help="Check cached URLs again.")] = False,
    timeout: Annotated[float, typer.Option("--timeout", min=1.0)] = 20.0,
    runs_dir: RunsDirOption = RUNS_DIR,
    url_status: Annotated[Path, typer.Option("--url-status")] = URL_STATUS_FILE,
) -> None:
    """Resolve every URL cited in a run; results go to data/cache/url_status.jsonl."""
    try:
        runs_dir, run_id = locate_run(runs_dir, run)
    except RunStoreError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    urls = run_urls(runs_dir / run_id)
    cache = UrlStatusCache(url_status)
    checker = UrlChecker.create(timeout_s=timeout)
    try:
        summary = check_urls(urls, cache, checker, force=force)
    finally:
        checker.client.close()
    verdicts = Counter(entry.verdict for entry in summary.checked)
    typer.echo(
        f"Run {run_id}: {len(urls)} URLs, {len(summary.checked)} checked, "
        f"{summary.cached} already cached "
        f"(ok {verdicts['ok']}, fabricated {verdicts['fabricated']}, "
        f"unverified {verdicts['unverified']})"
    )
    for entry in summary.checked:
        if entry.verdict != "ok":
            typer.echo(f"  {entry.verdict:<11} {entry.status or '-'} {entry.url}")


# --- corpus ---------------------------------------------------------------------------------

app.add_typer(corpus_app, name="corpus")
app.add_typer(label_app, name="label")


# --- Stubs ----------------------------------------------------------------------------------

# Subcommand name -> help text. Order is the order shown in --help.
STUB_COMMANDS: dict[str, str] = {
    "site": "Build the static results site.",
}

_PASSTHROUGH = {"allow_extra_args": True, "ignore_unknown_options": True}


def _make_stub(name: str) -> Callable[[typer.Context], None]:
    def stub(ctx: typer.Context) -> None:
        typer.echo(f"indoground {name}: not implemented yet", err=True)
        raise typer.Exit(code=NOT_IMPLEMENTED_EXIT_CODE)

    stub.__name__ = f"{name}_stub"
    return stub


for _name, _help in STUB_COMMANDS.items():
    app.command(name=_name, help=_help, context_settings=_PASSTHROUGH)(_make_stub(_name))


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"indoground {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=_version_callback,
            is_eager=True,
            help="Show the version and exit.",
        ),
    ] = False,
) -> None:
    """Open benchmark and grounding layer for Indonesian LLM assistants."""
    # Windows encodes piped output as cp1252. A "?" there is better than a crash on a bullet.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    # API keys come from the environment; a local .env fills in what is not already set.
    load_dotenv(ENV_FILE, override=False)
