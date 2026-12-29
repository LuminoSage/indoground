"""`indoground label export` and `indoground label agree` (SPEC 9)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from indoground.labels import (
    KEY_FILE,
    LABELS_FILE,
    LabelError,
    agreement,
    choose,
    export,
    read_labels,
    render,
)
from indoground.paths import ITEMS_DIR, REPO_ROOT, RUNS_DIR
from indoground.report import ReportError, RunData, load_run
from indoground.runner import load_items
from indoground.runstore import RunStoreError, locate_run

label_app = typer.Typer(
    help="Export answers for labelling by a person, and measure the agreement.",
    no_args_is_help=True,
)
AGREEMENT_FILE = "agreement.md"


def _load(reference: str, runs_dir: Path) -> tuple[str, RunData]:
    folder, run_id = locate_run(runs_dir, reference)
    path = (folder / run_id).resolve()
    name = path.relative_to(REPO_ROOT) if path.is_relative_to(REPO_ROOT) else path
    return name.as_posix(), load_run(folder, run_id)


@label_app.command("export")
def label_export(
    runs: Annotated[list[str], typer.Argument(help="Scored runs: ids or folders.")],
    out: Annotated[Path, typer.Option("--out", help="Folder for the CSV and the key.")],
    page: Annotated[
        Path | None, typer.Option("--page", help="The labelling page (default: in runs/).")
    ] = None,
    n: Annotated[int, typer.Option("--n", help="How many answers.")] = 50,
    seed: Annotated[int, typer.Option("--seed")] = 0,
    exclude: Annotated[
        list[str] | None, typer.Option("--exclude", help="Item id to leave out (repeatable).")
    ] = None,
    items: Annotated[Path, typer.Option("--items")] = ITEMS_DIR,
    runs_dir: Annotated[Path, typer.Option("--runs-dir")] = RUNS_DIR,
) -> None:
    """Draw answers for a person to judge. The scorer's verdict is not shown anywhere."""
    page = page or RUNS_DIR / f"{out.name}.html"
    try:
        loaded = [_load(reference, runs_dir) for reference in runs]
        choices = choose(loaded, n, seed, exclude or ())
        export(choices, {item.id: item for item in load_items(items)}, out, page, seed)
    except (LabelError, ReportError, RunStoreError, OSError, ValueError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"{len(choices)} answers: {out / LABELS_FILE}, key {out / KEY_FILE}")
    typer.echo(f"Page with buttons: {page}")


@label_app.command("agree")
def label_agree(
    labels: Annotated[Path, typer.Option("--labels", help="The CSV with the verdicts filled in.")],
    key: Annotated[Path | None, typer.Option("--key", help="Default: key.json beside it.")] = None,
    runs_dir: Annotated[Path, typer.Option("--runs-dir")] = RUNS_DIR,
) -> None:
    """Cohen's kappa, the confusion matrix and every disagreement."""
    key = key or labels.with_name(KEY_FILE)
    try:
        found = json.loads(key.read_text(encoding="utf-8"))
        names = dict.fromkeys(row["run"] for row in found["rows"])
        runs = {
            name: _load(str(name if Path(name).is_absolute() else REPO_ROOT / name), runs_dir)[1]
            for name in names
        }
        text = render(agreement(read_labels(labels), found, runs))
    except (LabelError, ReportError, RunStoreError, OSError, ValueError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    key.with_name(AGREEMENT_FILE).write_text(text, encoding="utf-8", newline="\n")
    typer.echo(text)
