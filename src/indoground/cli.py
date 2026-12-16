"""Command line interface for IndoGround.

Subcommands that have not landed yet (see docs/BUILD_PLAN.md) are stubs: a stub accepts any
arguments, prints "not implemented yet" and exits with code 2, so scripts fail loudly.
"""

from __future__ import annotations

import datetime as dt
import zipfile
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Annotated

import typer
from dotenv import load_dotenv

from indoground import __version__
from indoground.allowlist import Allowlist
from indoground.config import load_system_config
from indoground.io import JsonlError
from indoground.itemstore import (
    ItemStoreError,
    compute_stats,
    import_seed,
    load_all,
    replace_generated,
)
from indoground.models import build_model
from indoground.paths import (
    ALLOWLIST_FILE,
    ENV_FILE,
    GENERATION_CACHE_DIR,
    ITEMS_DIR,
    RUNS_DIR,
    SEED_FILE,
)
from indoground.runner import RunRequest, load_items, run_generation, summarize
from indoground.runstore import (
    RunStoreError,
    pack_run,
    resolve_run_id,
    unpack_run,
    write_latest,
)
from indoground.validate import validate_path

app = typer.Typer(
    name="indoground",
    help="Open benchmark and grounding layer for Indonesian LLM assistants.",
    no_args_is_help=True,
    add_completion=False,
)

NOT_IMPLEMENTED_EXIT_CODE = 2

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


# --- gen ------------------------------------------------------------------------------------

MODES = ("closed", "context", "layer")


@app.command("gen")
def gen(
    system: Annotated[Path, typer.Option("--system", help="System config YAML.")],
    mode: Annotated[str, typer.Option("--mode", help="closed, context or layer.")],
    items: Annotated[Path, typer.Option("--items", help="Items folder or JSONL file.")] = ITEMS_DIR,
    category: Annotated[str | None, typer.Option("--category", help="Only this category.")] = None,
    limit: Annotated[int | None, typer.Option("--limit", min=1, help="First N items.")] = None,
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
) -> None:
    """Generate model outputs for one system and mode (SPEC 7)."""
    if mode not in MODES:
        typer.echo(f"unknown mode {mode!r}; choose from {', '.join(MODES)}", err=True)
        raise typer.Exit(code=2)
    if mode == "layer":
        typer.echo("layer mode is not available yet; it lands in phase 6", err=True)
        raise typer.Exit(code=2)
    try:
        config = load_system_config(system)
        every_item = load_items(items)
        model = build_model(config, every_item)
        request = RunRequest(
            system=config,
            mode=mode,
            items_path=items,
            runs_dir=runs_dir,
            cache_dir=cache_dir,
            category=category,
            limit=limit,
            run_id=run_id,
            force=force,
            concurrency=concurrency,
        )
        result = run_generation(request, model, items=every_item)
    except (OSError, ValueError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(summarize(result))
    typer.echo(f"Output: {result.run_dir}")
    for line in result.errors[:10]:
        typer.echo(f"  error {line}")
    if len(result.errors) > 10:
        typer.echo(f"  ... and {len(result.errors) - 10} more (see log.txt)")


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


# --- Stubs ----------------------------------------------------------------------------------

# Subcommand name -> help text. Order is the order shown in --help.
STUB_COMMANDS: dict[str, str] = {
    "score": "Score a run's generations.",
    "report": "Write reports for one or more runs.",
    "urls": "Check URLs cited in a run's outputs.",
    "corpus": "Fetch, build and search the source corpus.",
    "answer": "Answer one question with the grounding layer.",
    "label": "Export items for manual labelling and measure agreement.",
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
    # API keys come from the environment; a local .env fills in what is not already set.
    load_dotenv(ENV_FILE, override=False)
