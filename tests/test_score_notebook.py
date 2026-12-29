"""notebooks/kaggle_score.ipynb: structure, finding the runs, and the scoring loop with fakes."""

from __future__ import annotations

import json
import re
import shutil
import sys
import zipfile
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from indoground.paths import REPO_ROOT


def _cells(name: str) -> dict[str, str]:
    notebook = json.loads((REPO_ROOT / "notebooks" / name).read_text(encoding="utf-8"))
    for cell in notebook["cells"]:
        if cell["cell_type"] == "code":
            assert cell["outputs"] == [] and cell["execution_count"] is None
    return {c["id"]: "".join(c["source"]) for c in notebook["cells"]}


CELLS = _cells("kaggle_score.ipynb")
GENERATE = _cells("kaggle_generate.ipynb")
CODE = ("parameters", "helpers", "repo", "runs", "score", "report")


@pytest.mark.parametrize("cell_id", CODE)
def test_code_cells_compile(cell_id: str) -> None:
    compile(CELLS[cell_id], cell_id, "exec")


def test_uses_the_same_checkout_and_uv_version_as_the_generate_notebook() -> None:
    assert CELLS["repo"] == GENERATE["repo"]
    pin = re.compile(r'UV_VERSION = "([\d.]+)"')
    assert pin.findall(CELLS["parameters"]) == pin.findall(GENERATE["parameters"])


def test_no_keys_or_tokens() -> None:
    text = "\n".join(CELLS.values())
    assert not re.search(r"hf_[A-Za-z0-9]{8}|sk-[a-z]{3}|api[_-]?key|get_secret", text, re.I)


class FakeKaggle:
    """Stands in for the shell. `unpack` and `score` leave the files the real commands would."""

    def __init__(self, tmp_path: Path, unscored: tuple[int, ...] = (0,)) -> None:
        self.repo, self.input, self.out = (tmp_path / n for n in ("repo", "input", "out"))
        for folder in (self.repo / "runs", self.input, self.out):
            folder.mkdir(parents=True)
        self.commands: list[str] = []
        self.unscored = list(unscored)  # incomplete items after each scoring pass
        self.shown: list[str] = []

    def add_run(self, run_id: str, zipped: bool = True, questions: str = "data/items") -> None:
        folder = self.input / "outputs" / run_id
        folder.mkdir(parents=True)
        manifest = {
            "run_id": run_id,
            "counts": {"selected": 2, "errors": 0},
            "items_file_hashes": {f"{questions}/waktu.jsonl": "ab" * 32},
        }
        (folder / "manifest.json").write_text(json.dumps(manifest))
        if zipped:
            with zipfile.ZipFile(self.input / f"{run_id}.zip", "w") as archive:
                archive.write(folder / "manifest.json", f"{run_id}/manifest.json")
            shutil.rmtree(folder)

    def sh(self, command: str, cwd: Path | None = None) -> None:
        self.commands.append(command)
        if " runs unpack " in command:
            with zipfile.ZipFile(command.split("'")[1]) as archive:
                archive.extractall(self.repo / "runs")
        if " score " in command:
            run_id = re.search(r"--run (\S+)", command)[1]
            missing = self.unscored.pop(0) if self.unscored else 0
            rows = [
                {"item_id": f"waktu-{n}", "score": None if n < missing else 1.0} for n in (0, 1)
            ]
            lines = "\n".join(json.dumps(row) for row in rows)
            (self.repo / "runs" / run_id / "scores.jsonl").write_text(lines + "\n")
        if " report " in command:
            folder = self.repo / re.search(r"--out (\S+)", command)[1]
            folder.mkdir(parents=True)
            (folder / "report.md").write_text("# Laporan")

    def run(self, monkeypatch: pytest.MonkeyPatch, *cells: str, **parameters: Any) -> dict:
        display = ModuleType("IPython.display")
        display.Markdown, display.display = str, self.shown.append  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "IPython", ModuleType("IPython"))
        monkeypatch.setitem(sys.modules, "IPython.display", display)
        scope: dict[str, Any] = {}
        exec(CELLS["parameters"], scope)
        exec(CELLS["helpers"], scope)
        scope |= {"sh": self.sh, "REPO": self.repo, "INPUT": self.input, "OUT": self.out}
        scope |= parameters
        for cell_id in cells or ("runs", "score", "report"):
            exec(CELLS[cell_id], scope)
        return scope


def test_scores_every_run_and_packs_the_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kaggle = FakeKaggle(tmp_path)
    kaggle.add_run("a-closed")
    kaggle.add_run("b-closed", zipped=False)  # Kaggle unpacked this one itself
    scope = kaggle.run(monkeypatch)
    assert scope["run_ids"] == ["a-closed", "b-closed"]
    kinds = [re.search(r"indoground (\w+(?: check| unpack)?)", c)[1] for c in kaggle.commands]
    assert kinds == ["runs unpack", "urls check", "score", "urls check", "score", "report"]
    assert all("--provider kaggle" in c for c in kaggle.commands if " score " in c)
    assert kaggle.commands[-1].endswith(
        "--runs a-closed b-closed --items data/items --out reports/baseline"
    )
    with zipfile.ZipFile(kaggle.out / "baseline-scored.zip") as archive:
        assert {"runs/a-closed/scores.jsonl", "reports/baseline/report.md"} <= set(
            archive.namelist()
        )
    assert kaggle.shown == ["# Laporan"]


def test_layer_runs_are_compared_with_a_setup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kaggle = FakeKaggle(tmp_path)
    kaggle.add_run("a-layer-base")
    kaggle.add_run("a-layer-full")
    kaggle.run(monkeypatch, REPORT="reports/layer", COMPARE="base")
    assert kaggle.commands[-1].endswith(
        "--runs a-layer-base a-layer-full --items data/items --out reports/layer --compare base"
    )
    with zipfile.ZipFile(kaggle.out / "layer-scored.zip") as archive:
        assert "reports/layer/report.md" in archive.namelist()


def test_held_out_questions_get_a_report_of_their_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kaggle = FakeKaggle(tmp_path)
    kaggle.add_run("a-layer-base", questions="data/heldout")
    kaggle.add_run("b-layer-full_v2", questions="data/heldout")
    kaggle.add_run("c-layer-full_v2")
    kaggle.run(monkeypatch, REPORT="reports/v2", COMPARE="base")
    scored = [c.split(" --run ")[1] for c in kaggle.commands if " score " in c]
    assert scored == [
        "a-layer-base --items data/heldout --provider kaggle",
        "b-layer-full_v2 --items data/heldout --provider kaggle",
        "c-layer-full_v2 --items data/items --provider kaggle",
    ]
    known, heldout = [c.split(" report ")[1] for c in kaggle.commands if " report " in c]
    # Nothing to compare with among the known questions: no `base` run was made.
    assert known == "--runs c-layer-full_v2 --items data/items --out reports/v2"
    assert heldout == (
        "--runs a-layer-base b-layer-full_v2 --items data/heldout --out reports/v2-heldout "
        "--compare base"
    )
    with zipfile.ZipFile(kaggle.out / "v2-scored.zip") as archive:
        names = set(archive.namelist())
    assert {"reports/v2/report.md", "reports/v2-heldout/report.md"} <= names
    assert len(kaggle.shown) == 2


def test_incomplete_items_get_one_more_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kaggle = FakeKaggle(tmp_path, unscored=(2, 1))
    kaggle.add_run("a-closed")
    scope = kaggle.run(monkeypatch, "runs", "score")
    assert sum(" score " in c for c in kaggle.commands) == 2
    assert scope["left"] == {"a-closed": ["waktu-0"]}


def test_runs_can_be_chosen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    kaggle = FakeKaggle(tmp_path)
    kaggle.add_run("a-closed")
    kaggle.add_run("b-closed")
    assert kaggle.run(monkeypatch, "runs", RUNS=["b-closed"])["run_ids"] == ["b-closed"]


def test_missing_input_says_what_to_do(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(RuntimeError, match="Add Input"):
        FakeKaggle(tmp_path).run(monkeypatch, "runs")
