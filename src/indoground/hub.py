"""The two Hugging Face pages: the dataset with its card, and the results site (SPEC 14.2).

`stage` writes both as folders, so they can be looked at and tested before anything is sent. The
dataset is made for reading and filtering: every row has every column, because the dataset viewer
needs that. The files the harness reads are the ones in the code repository.

`upload` sends one folder. In GitHub Actions it needs no stored key: Hugging Face trusts the
workflow named in the settings of the repo ("trusted publisher"), and `hf` gets a token that works
for that one repo and one hour.
"""

from __future__ import annotations

import datetime as dt
import os
import re
import subprocess
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml

from indoground import __version__
from indoground.io import write_jsonl
from indoground.labels import verdict_of
from indoground.paths import HELDOUT_DIR, ITEMS_DIR, REPO_ROOT, RESULTS_DIR
from indoground.runner import load_items
from indoground.schema import Item
from indoground.site.build import PublishConfig, build_site
from indoground.site.data import SiteRun, find_runs, load_site_run

# Looked up on 2026-12-31. Publishing without a stored key needs 1.19.0 or newer.
HUB_PACKAGE = "huggingface_hub==2.8.0"
CARD = REPO_ROOT / "docs" / "DATASET_CARD.md"
DATA_LICENSE = REPO_ROOT / "DATA_LICENSE"
AGREEMENT = Path("v0.1-labels") / "agreement.md"  # in results/
DATASET, SPACE = "dataset", "space"

# A column is the name of a type, a list with one type, or a dictionary of columns.
# Dates need their own type: read as text, they come out as "2026-12-16 00:00:00".
Columns = Mapping[str, Any]
DATE, TIME = "date32", "timestamp[s, tz=UTC]"
_NUMBER: Columns = {
    "value": "float64",
    "unit": "string",
    "period": "string",
    "rel_tol": "float64",
    "abs_tol": "float64",
    "distractors": [{"value": "float64", "label": "string"}],
}
QUESTIONS: Columns = {
    "id": "string",
    "category": "string",
    "question": "string",
    "channel": "string",
    "now_utc": TIME,
    "context_docs": [
        {
            "doc_id": "string",
            "title": "string",
            "publisher": "string",
            "published": DATE,
            "text": "string",
            "source_url": "string",
            "synthetic": "bool",
        }
    ],
    "gold": {
        "type": "string",
        "date": DATE,
        "time": "string",
        "zone": "string",
        "targets": [{"place": "string", "time": "string", "zone": "string"}],
        **_NUMBER,
        "values": ["float64"],
        "key_facts": ["string"],
        "acceptable_domains": ["string"],
        "closed_book_expectation": "string",
        "number": _NUMBER,
        "reason": "string",
    },
    "checks": ["string"],
    "modes": ["string"],
    "as_of": DATE,
    "tags": ["string"],
    "difficulty": "int64",
    "provenance": {
        "method": "string",
        "sources": [
            {
                "url": "string",
                "title": "string",
                "publisher": "string",
                "published": DATE,
                "locator": "string",
            }
        ],
        "generator": "string",
        "verified_by": "string",
        "verified_on": DATE,
        "notes": "string",
    },
}
ANSWERS: Columns = {
    "question_id": "string",
    "category": "string",
    "question": "string",
    "system": "string",
    "setup": "string",
    "mode": "string",
    "answer": "string",
    "score": "float64",
    "verdict": "string",
    "problems": ["string"],
    "checks": [{"name": "string", "status": "string"}],
    "read_by": "string",
    "finish_reason": "string",
    "tokens_in": "int64",
    "tokens_out": "int64",
    "latency_ms": "int64",
    "release": "string",
    "run_id": "string",
}


class HubError(ValueError):
    pass


# --- Rows -----------------------------------------------------------------------------------


def fit(value: Any, columns: Any) -> Any:
    """The value with every column present; one without a value is null. A column that is not
    listed is an error, so nothing is left out unnoticed."""
    if value is None:
        return None
    if isinstance(columns, Mapping):
        if unknown := set(value) - set(columns):
            raise HubError(f"no column for {', '.join(sorted(unknown))}")
        return {name: fit(value.get(name), column) for name, column in columns.items()}
    if isinstance(columns, list):
        return [fit(part, columns[0]) for part in value]
    return float(value) if columns == "float64" else value


def question_row(item: Item) -> dict[str, Any]:
    data = item.model_dump(mode="json", exclude={"status", "todo", "created_on"})
    return fit(data, QUESTIONS)


def answer_rows(run: SiteRun, items: Mapping[str, Item]) -> list[dict[str, Any]]:
    rows = []
    for score in sorted(run.data.scores, key=lambda s: s.item_id):
        generation = run.generations[score.item_id]
        row = {
            "question_id": score.item_id,
            "category": score.category,
            "question": items[score.item_id].question,
            "system": run.data.system_id,
            "setup": run.setup,
            "mode": run.data.mode,
            "answer": generation.output_text,
            "score": score.score,
            "verdict": None if score.score is None else verdict_of(score.score),
            "problems": score.failure_tags,
            "checks": [{"name": check.name, "status": check.status} for check in score.checks],
            "read_by": score.extraction,
            "finish_reason": generation.finish_reason,
            "tokens_in": generation.tokens_in,
            "tokens_out": generation.tokens_out,
            "latency_ms": generation.latency_ms,
            "release": run.release,
            "run_id": run.run_id,
        }
        rows.append(fit(row, ANSWERS))
    return rows


# --- Cards ----------------------------------------------------------------------------------


def features(columns: Columns) -> list[dict[str, Any]]:
    """The columns as Hugging Face writes them in a card. Without this list the types are guessed
    from the rows, and a column that is empty in one file does not fit the other."""

    def typed(column: Any) -> dict[str, Any]:
        if isinstance(column, Mapping):
            return {"struct": features(column)}
        if isinstance(column, list):
            inner = typed(column[0])
            return {"list": inner.get("dtype") or inner["struct"]}
        return {"dtype": column}

    return [{"name": name, **typed(column)} for name, column in columns.items()]


def card(meta: Mapping[str, Any], body: str) -> str:
    front = yaml.safe_dump(dict(meta), sort_keys=False, allow_unicode=True, width=100)
    return f"---\n{front}---\n\n{body.lstrip()}"


def read_card(path: Path = CARD) -> tuple[dict[str, Any], str]:
    found = re.fullmatch(r"---\n(.*?)\n---\n(.*)", path.read_text(encoding="utf-8"), re.DOTALL)
    if not found:
        raise HubError(f"{path.name} does not start with its metadata")
    return yaml.safe_load(found[1]), found[2]


def dataset_card() -> str:
    meta, body = read_card()
    known = {"questions": QUESTIONS, "answers": ANSWERS}
    info = [
        {"config_name": config["config_name"], "features": features(known[config["config_name"]])}
        for config in meta["configs"]
    ]
    return card(meta | {"dataset_info": info}, body)


def space_card(config: PublishConfig) -> str:
    meta = {
        "title": "IndoGround results",
        "emoji": "🕗",
        "colorFrom": "indigo",
        "colorTo": "blue",
        "sdk": "static",
        "app_file": "index.html",
        # A bar above the site. The other choice, "mini", floats over the menu on a tablet.
        "header": "default",
        "pinned": False,
        "license": "apache-2.0",
        "short_description": "Indonesian LLM answers, with and without grounding",
        "datasets": [config.hf_dataset],
        "tags": ["benchmark", "indonesian"],
    }
    body = f"""# IndoGround results

Every answer of three open language models to 231 questions in Indonesian, with and without a
grounding layer. Built with `indoground site build` from the [code repository]({config.github});
changes made here are overwritten.
"""
    return card(meta, body)


# --- Stage and upload -----------------------------------------------------------------------


def check_ready(results: Path = RESULTS_DIR, tag: str | None = None) -> None:
    """Stop before publishing something unfinished."""
    if not (results / AGREEMENT).is_file():
        raise HubError(
            f"{AGREEMENT.as_posix()} is missing: check the scorer against human labels first"
        )
    if tag is not None and tag != f"v{__version__}":
        raise HubError(f"the tag is {tag}, but the project is at version {__version__}")


def stage(
    out: Path,
    config: PublishConfig,
    folders: Iterable[Path] = (RESULTS_DIR,),
    items_dir: Path = ITEMS_DIR,
    heldout_dir: Path = HELDOUT_DIR,
) -> dict[str, int]:
    """Write `out/dataset` and `out/space`. Returns the number of rows per file."""
    folders = list(folders)
    if out.exists() and any(out.iterdir()):
        raise HubError(f"{out} is not empty")
    dataset = out / DATASET
    sets = {"first": load_items(items_dir), "new": load_items(heldout_dir)}
    items = {item.id: item for found in sets.values() for item in found}
    rows: dict[str, list[dict[str, Any]]] = {
        f"questions/{name}.jsonl": [question_row(i) for i in found if i.status == "ready"]
        for name, found in sets.items()
    }
    for path in find_runs(folders):
        run = load_site_run(path, items_dir, heldout_dir)
        rows.setdefault(f"answers/{run.group.id}.jsonl", []).extend(answer_rows(run, items))
    for name, found_rows in rows.items():
        write_jsonl(dataset / name, found_rows)
    (dataset / "README.md").write_text(dataset_card(), encoding="utf-8", newline="\n")
    (dataset / "LICENSE").write_bytes(DATA_LICENSE.read_bytes())

    build_site(folders, out / SPACE, items_dir, heldout_dir, config)
    (out / SPACE / "README.md").write_text(space_card(config), encoding="utf-8", newline="\n")
    return {name: len(found_rows) for name, found_rows in rows.items()}


def as_written(value: Any) -> Any:
    """A loaded value as it stands in the file: dates and times as text again."""
    if isinstance(value, dt.datetime):
        return f"{value:%Y-%m-%dT%H:%M:%SZ}"
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, dict):
        return {name: as_written(part) for name, part in value.items()}
    return [as_written(part) for part in value] if isinstance(value, list) else value


Run = Callable[..., Any]


def upload(
    kind: str, folder: Path, config: PublishConfig, message: str, run: Run = subprocess.run
) -> Sequence[str]:
    """Make the repo hold exactly the files of this folder. The repo must exist already."""
    if not (folder / "README.md").is_file():
        raise HubError(f"nothing staged in {folder}")
    repo = config.hf_dataset if kind == DATASET else config.hf_space
    command = ["uvx", "--from", HUB_PACKAGE, "hf", "upload", repo, str(folder), "."]
    command += ["--repo-type", kind, "--delete", "*", "--commit-message", message]
    # Says which repo the token of a trusted publisher is for. Ignored when `hf` is signed in.
    environment = os.environ | {"HF_OIDC_RESOURCE": f"{kind}s/{repo}"}
    run(command, env=environment, check=True)
    return command
