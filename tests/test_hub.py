"""What goes to Hugging Face (SPEC 14.2): complete rows, right cards, and no upload by accident."""

from __future__ import annotations

import datetime as dt
import json
import shutil
import tomllib
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
import yaml

from indoground import __version__
from indoground.extract import EXTRACTOR_MODEL
from indoground.hub import (
    AGREEMENT,
    ANSWERS,
    CARD,
    HUB_PACKAGE,
    QUESTIONS,
    HubError,
    as_written,
    check_ready,
    features,
    fit,
    read_card,
    stage,
    upload,
)
from indoground.io import read_jsonl
from indoground.judge import JUDGE_MODEL
from indoground.paths import HELDOUT_DIR, ITEMS_DIR, REPO_ROOT, RESULTS_DIR
from indoground.runner import load_items
from indoground.schema import Item
from indoground.site.build import load_publish_config

CONFIG = load_publish_config()
RESULTS = (REPO_ROOT / "docs" / "RESULTS.md").read_text(encoding="utf-8")
README = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "publish.yml"


@pytest.fixture(scope="module")
def staged(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("hub") / "hf"
    stage(out, CONFIG)
    return out


def rows(staged: Path, name: str) -> list[dict[str, Any]]:
    return read_jsonl(staged / "dataset" / f"{name}.jsonl")


# --- Rows -----------------------------------------------------------------------------------


def same_columns(value: Any, columns: Any) -> None:
    """Every row has every column with one type, which is what the dataset viewer needs."""
    kinds = {"string": str, "float64": float, "int64": int, "bool": bool, "date32": str}
    if value is None:
        return
    if isinstance(columns, dict):
        assert list(value) == list(columns)
        for name, column in columns.items():
            same_columns(value[name], column)
    elif isinstance(columns, list):
        for part in value:
            same_columns(part, columns[0])
    else:
        assert type(value) is kinds.get(columns, str)
        if columns == "date32":
            dt.date.fromisoformat(value)


@pytest.mark.parametrize("name", ["new", "first"])
def test_question_rows(staged: Path, name: str) -> None:
    found = rows(staged, f"questions/{name}")
    for row in found:
        same_columns(row, QUESTIONS)
    source = load_items(HELDOUT_DIR if name == "new" else ITEMS_DIR)
    assert [row["id"] for row in found] == [item.id for item in source]
    for row, item in zip(found, source, strict=True):
        assert strip(row) == strip(item.model_dump(mode="json")) | {}


def strip(value: Any) -> Any:
    """Without empty values and the fields that only matter while an item is written."""
    if isinstance(value, dict):
        left = {k: strip(v) for k, v in value.items() if v is not None}
        return {k: v for k, v in left.items() if k not in ("status", "todo", "created_on")}
    return [strip(part) for part in value] if isinstance(value, list) else value


@pytest.mark.parametrize("name", ["new", "first", "alone"])
def test_answer_rows(staged: Path, name: str) -> None:
    found = rows(staged, f"answers/{name}")
    for row in found:
        same_columns(row, ANSWERS)
        assert (row["mode"] == "layer") == (name != "alone")
        assert row["verdict"] == {1.0: "right", 0.5: "partly", 0.0: "wrong"}[row["score"]]
    asked = {row["id"] for row in rows(staged, f"questions/{'new' if name == 'new' else 'first'}")}
    assert {row["question_id"] for row in found} <= asked


def test_a_field_without_a_column_is_an_error() -> None:
    columns = {"a": "string", "b": {"c": "float64"}}
    assert fit({"b": {"c": 1}}, columns) == {"a": None, "b": {"c": 1.0}}
    with pytest.raises(HubError, match="no column for d"):
        fit({"b": {"d": 1}}, columns)


def test_columns_in_the_card() -> None:
    columns = {"a": "string", "b": ["string"], "c": [{"d": "date32"}], "e": {"f": "bool"}}
    assert features(columns) == [
        {"name": "a", "dtype": "string"},
        {"name": "b", "list": "string"},
        {"name": "c", "list": [{"name": "d", "dtype": "date32"}]},
        {"name": "e", "struct": [{"name": "f", "dtype": "bool"}]},
    ]


def test_loaded_dates_compare_with_the_file() -> None:
    noon = dt.datetime(2026, 12, 31, 12, 0, tzinfo=dt.UTC)
    assert as_written([{"a": noon, "b": noon.date(), "c": None}]) == [
        {"a": "2026-12-31T12:00:00Z", "b": "2026-12-31", "c": None}
    ]


# --- Cards ----------------------------------------------------------------------------------


def table(text: str, start: str) -> list[list[str]]:
    """The rows of the markdown table whose first line starts with `start`."""
    lines = text[text.index(start) :].splitlines()
    end = next((n for n, line in enumerate(lines) if not line.startswith("|")), len(lines))
    return [[c.strip() for c in line.strip("|").split("|")] for line in lines[2:end]]


def test_dataset_card_names_every_file(staged: Path) -> None:
    meta, body = read_card(staged / "dataset" / "README.md")
    named = {part["path"] for config in meta["configs"] for part in config["data_files"]}
    folder = staged / "dataset"
    assert named == {p.relative_to(folder).as_posix() for p in folder.rglob("*.jsonl")}
    assert {info["config_name"] for info in meta["dataset_info"]} == {"questions", "answers"}
    assert (staged / "dataset" / "LICENSE").is_file()
    assert f"load_dataset({json.dumps(CONFIG.hf_dataset)}, " in body
    assert f"https://huggingface.co/spaces/{CONFIG.hf_space}" in body
    assert CONFIG.github in body


def test_dataset_card_has_the_right_numbers(staged: Path) -> None:
    text = CARD.read_text(encoding="utf-8")
    items: list[Item] = [*load_items(ITEMS_DIR), *load_items(HELDOUT_DIR)]
    first = Counter(item.category for item in load_items(ITEMS_DIR))
    new = Counter(item.category for item in load_items(HELDOUT_DIR))
    for name, _, new_count, first_count in table(text, "| Category | Asks for |")[:-1]:
        category = name.strip("`")
        assert (int(new_count), int(first_count)) == (new[category], first[category])
    for name, count, _ in table(text, "| Split | Rows |"):
        assert int(count.replace(",", "")) == len(rows(staged, f"answers/{name.strip('`')}"))
    by_code = sum(item.provenance.verified_by == "code" for item in items)
    assert f"companies ({by_code}) come from code" in text
    assert f"about real facts ({len(items) - by_code})" in text
    assert f"{len(items)} questions" in text
    answers = sum(len(rows(staged, f"answers/{name}")) for name in ("new", "first", "alone"))
    assert f"{answers:,} scored answers of five open models" in text
    systems = {name.strip("`") for name, *_ in table(text, "| `system` | Model |")}
    assert systems == {row["system"] for row in rows(staged, "answers/new")}
    assert f"`{EXTRACTOR_MODEL}`" in text and f"`{JUDGE_MODEL}`" in text


@pytest.mark.parametrize("text", [CARD.read_text(encoding="utf-8"), README], ids=["card", "readme"])
def test_result_tables_are_copies_of_the_published_one(text: str) -> None:
    for section, model in (("New questions", "Sahabat-AI 9B"), ("GoTo's 27B model", "GoTo-AI 27B")):
        start = f"| Category | Questions | {model} |"
        assert table(text, start) == table(RESULTS[RESULTS.index(f"## {section}\n") :], start)


def test_space_card(staged: Path) -> None:
    meta, _ = read_card(staged / "space" / "README.md")
    assert (meta["sdk"], meta["app_file"]) == ("static", "index.html")
    assert (staged / "space" / meta["app_file"]).is_file()
    assert meta["header"] == "default"  # "mini" covers the menu in a narrow window
    assert meta["datasets"] == [CONFIG.hf_dataset]
    assert len(meta["short_description"]) <= 60  # Hugging Face cuts off longer ones
    palette = {"red", "yellow", "green", "blue", "indigo", "purple", "pink", "gray"}
    assert {meta["colorFrom"], meta["colorTo"]} <= palette


# --- Nothing goes out by accident -----------------------------------------------------------


def test_not_ready_without_human_labels(tmp_path: Path) -> None:
    check_ready()
    check_ready(tag=f"v{__version__}")
    with pytest.raises(HubError, match="human labels"):
        check_ready(tmp_path)
    with pytest.raises(HubError, match=f"at version {__version__}"):
        check_ready(tag="v9.9.9")
    assert (RESULTS_DIR / AGREEMENT).is_file()


def test_stage_never_overwrites(staged: Path) -> None:
    with pytest.raises(HubError, match="not empty"):
        stage(staged, CONFIG)


@pytest.mark.parametrize("kind", ["dataset", "space"])
def test_upload_command(staged: Path, kind: str) -> None:
    calls: list[dict[str, Any]] = []

    def run(command: list[str], **options: Any) -> None:
        calls.append({"command": command, **options})

    upload(kind, staged / kind, CONFIG, "IndoGround", run=run)
    repo = CONFIG.hf_dataset if kind == "dataset" else CONFIG.hf_space
    [call] = calls
    assert call["command"][:6] == ["uvx", "--from", HUB_PACKAGE, "hf", "upload", repo]
    assert call["command"][call["command"].index("--repo-type") + 1] == kind
    assert call["check"] is True
    assert call["env"]["HF_OIDC_RESOURCE"] == f"{kind}s/{repo}"


def test_nothing_to_upload(tmp_path: Path) -> None:
    with pytest.raises(HubError, match="nothing staged"):
        upload("dataset", tmp_path, CONFIG, "x", run=lambda *a, **k: pytest.fail("was run"))


def test_workflow_uploads_only_on_a_tag_or_when_asked() -> None:
    flow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    triggers = flow[True]  # YAML reads the key `on` as true
    assert triggers["push"] == {"tags": ["v*"]}
    assert triggers["workflow_dispatch"]["inputs"]["upload"]["default"] is False
    build, send = flow["jobs"]["build"], flow["jobs"]["upload"]
    assert send["needs"] == "build"
    assert send["if"] == "github.event_name == 'push' || inputs.upload"
    # Only the job that uploads may ask for a token, and no key is stored anywhere.
    assert flow["permissions"] == {"contents": "read"} and "permissions" not in build
    assert send["permissions"] == {"contents": "read", "id-token": "write"}
    assert "secrets." not in WORKFLOW.read_text(encoding="utf-8")
    assert not any("upload dataset" in step.get("run", "") for step in build["steps"])


def test_the_version_is_the_same_everywhere() -> None:
    project = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    citation = yaml.safe_load((REPO_ROOT / "CITATION.cff").read_text(encoding="utf-8"))
    assert project["version"] == citation["version"] == __version__
    assert citation["repository-code"] == CONFIG.github
    for text in (README, CARD.read_text(encoding="utf-8")):
        assert f"Version {__version__}" in text


def test_the_upload_tool_is_the_locked_version() -> None:
    lock = tomllib.loads((REPO_ROOT / "uv.lock").read_text(encoding="utf-8"))
    locked = {package["name"]: package.get("version") for package in lock["package"]}
    assert HUB_PACKAGE == f"huggingface_hub=={locked['huggingface-hub']}"
    assert shutil.which("uv") is None or shutil.which("uvx") is not None
