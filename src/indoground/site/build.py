"""`indoground site build` (SPEC 13): the results explorer as plain files for any static host.

The site is made from published runs only (`results/`). Nothing is asked of a model or a server.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

import typer
import yaml
from pydantic import BaseModel, ConfigDict, Field

from indoground import __version__
from indoground.paths import HELDOUT_DIR, ITEMS_DIR, PUBLISH_FILE, RESULTS_DIR, SITE_DIR
from indoground.site.data import SiteError, build_data

TEMPLATES = Path(__file__).with_name("templates")
MARKER = "site.json"  # in every folder made here; only such a folder is ever replaced
REPO_ID = r"^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*$"


class PublishConfig(BaseModel):
    """`configs/publish.yaml`: where the results are published."""

    model_config = ConfigDict(extra="forbid")

    github: str = Field(pattern=r"^https://github\.com/[^/\s]+/[^/\s]+$")
    hf_dataset: str = Field(pattern=REPO_ID)
    hf_space: str = Field(pattern=REPO_ID)

    @property
    def links(self) -> dict[str, str]:
        return {
            "github": self.github,
            "dataset": f"https://huggingface.co/datasets/{self.hf_dataset}",
        }


def load_publish_config(path: Path = PUBLISH_FILE) -> PublishConfig:
    return PublishConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


@dataclass(frozen=True)
class Built:
    folder: Path
    files: int
    size: int  # bytes
    counts: dict[str, int]


def _write_json(path: Path, content: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(content, ensure_ascii=False, separators=(",", ":"))
    path.write_text(text + "\n", encoding="utf-8", newline="\n")


def _clear(out: Path) -> None:
    """Empty `out`, but only when it holds an earlier site."""
    if not out.exists() or (out.is_dir() and not any(out.iterdir())):
        return
    if not (out / MARKER).is_file():
        raise SiteError(f"{out} holds other files; choose an empty folder")
    shutil.rmtree(out)


def build_site(
    folders: Iterable[Path],
    out: Path,
    items_dir: Path = ITEMS_DIR,
    heldout_dir: Path = HELDOUT_DIR,
    config: PublishConfig | None = None,
) -> Built:
    config = config or load_publish_config()
    about = {"version": __version__, "links": config.links}
    content = build_data(folders, items_dir, heldout_dir, about)
    _clear(out)
    shutil.copytree(TEMPLATES, out)
    for name, part in content.items():
        _write_json(out / "data" / f"{name}.json", part)
    counts = content["summary"]["counts"]
    _write_json(out / MARKER, {"made_by": "indoground site build", "version": __version__} | counts)
    files = [path for path in out.rglob("*") if path.is_file()]
    return Built(out, len(files), sum(path.stat().st_size for path in files), counts)


site_app = typer.Typer(help="The static results site.", no_args_is_help=True)


@site_app.command("build")
def site_build(
    runs: Annotated[
        list[Path] | None,
        typer.Option("--runs", help="A run, or a folder with runs (repeatable; default results/)."),
    ] = None,
    out: Annotated[Path, typer.Option("--out", help="Folder for the site.")] = SITE_DIR,
    items: Annotated[Path, typer.Option("--items", help="The first questions.")] = ITEMS_DIR,
    heldout: Annotated[Path, typer.Option("--heldout", help="The new questions.")] = HELDOUT_DIR,
) -> None:
    """Build the results explorer from published runs."""
    try:
        built = build_site(runs or [RESULTS_DIR], out, items, heldout)
    except (OSError, ValueError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    counts = built.counts
    typer.echo(
        f"Site with {counts['questions']} questions and {counts['answers']} answers from "
        f"{counts['runs']} runs: {built.folder} ({built.files} files, {built.size / 1e6:.1f} MB)"
    )
    typer.echo(f"Look at it with: python -m http.server --directory {built.folder}")
