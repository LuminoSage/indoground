"""Publish the questions, answers and results site on Hugging Face (SPEC 14.2).

    python scripts/publish_hf.py stage --out build/hf            write both folders, send nothing
    uv run --with datasets==5.2.0 python scripts/publish_hf.py check --from build/hf
    python scripts/publish_hf.py upload dataset --from build/hf  send one folder
    python scripts/publish_hf.py upload space --from build/hf

`.github/workflows/publish.yml` runs these. The work is in `indoground.hub`.
"""

from __future__ import annotations

import os
import subprocess
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any

import typer

from indoground import __version__
from indoground.hub import DATASET, SPACE, as_written, check_ready, read_card, stage, upload
from indoground.io import read_jsonl
from indoground.site.build import load_publish_config

app = typer.Typer(no_args_is_help=True, add_completion=False)
From = Annotated[Path, typer.Option("--from", help="The folder that `stage` wrote.")]


class Kind(StrEnum):
    dataset = DATASET
    space = SPACE


def _stop(error: Exception) -> typer.Exit:
    typer.echo(f"error: {error}", err=True)
    return typer.Exit(code=1)


@app.command("stage")
def stage_command(
    out: Annotated[Path, typer.Option("--out", help="An empty folder.")],
    tag: Annotated[str | None, typer.Option("--tag", help="The release, such as v0.1.0.")] = None,
) -> None:
    """Write the dataset and the site as folders. Nothing is sent."""
    try:
        check_ready(tag=tag)
        rows = stage(out, load_publish_config())
    except (OSError, ValueError) as exc:
        raise _stop(exc) from exc
    for name, count in rows.items():
        typer.echo(f"{count:>6} rows  {name}")
    typer.echo(f"Staged in {out}. Nothing was sent.")


@app.command()
def check(source: From) -> None:
    """Load the dataset as a user would, and compare every row with the file."""
    import datasets

    folder = source / DATASET
    for config in read_card(folder / "README.md")[0]["configs"]:
        name = config["config_name"]
        loaded = datasets.load_dataset(str(folder), name)
        for part in config["data_files"]:
            rows: list[Any] = list(read_jsonl(folder / part["path"]))
            if as_written(loaded[part["split"]].to_list()) != rows:
                raise _stop(ValueError(f"{part['path']} does not load as it was written"))
            typer.echo(f"{len(rows):>6} rows  {name}/{part['split']} loads as it was written")


@app.command("upload")
def upload_command(kind: Kind, source: From) -> None:
    """Send one folder. Files that are not in it are removed from the repo."""
    commit = os.environ.get("GITHUB_SHA", "")[:7] or "a local build"
    try:
        check_ready()
        message = f"IndoGround v{__version__} ({commit})"
        upload(kind.value, source / kind.value, load_publish_config(), message)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        raise _stop(exc) from exc


if __name__ == "__main__":
    app()
