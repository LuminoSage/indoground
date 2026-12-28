"""notebooks/kaggle_index.ipynb: structure, pins, and its own cells with the shell recorded."""

from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path
from typing import Any

import pytest

from indoground.corpus.build import CHUNKS_FILE, VECTORS_FILE
from indoground.corpus.index import load_retrieval_config
from indoground.paths import REPO_ROOT, RETRIEVAL_FILE


def _cells(name: str) -> dict[str, str]:
    notebook = json.loads((REPO_ROOT / "notebooks" / name).read_text(encoding="utf-8"))
    for cell in notebook["cells"]:
        if cell["cell_type"] == "code":
            assert cell["outputs"] == [] and cell["execution_count"] is None
    return {c["id"]: "".join(c["source"]) for c in notebook["cells"]}


CELLS = _cells("kaggle_index.ipynb")
GENERATE = _cells("kaggle_generate.ipynb")
SHARED = ("helpers", "repo", "ollama-install", "ollama-serve")
OWN = ("parameters", "passages", "embed", "result")


@pytest.mark.parametrize("cell_id", SHARED + OWN)
def test_code_cells_compile(cell_id: str) -> None:
    compile(CELLS[cell_id], cell_id, "exec")


@pytest.mark.parametrize("cell_id", SHARED)
def test_setup_is_the_same_as_in_the_generate_notebook(cell_id: str) -> None:
    assert CELLS[cell_id] == GENERATE[cell_id]


def test_pins_match_the_generate_notebook_and_the_retrieval_config() -> None:
    pin = re.compile(r'(?:OLLAMA|UV)_VERSION = "([\d.]+)"')
    assert len(pin.findall(CELLS["parameters"])) == 2
    assert pin.findall(CELLS["parameters"]) == pin.findall(GENERATE["parameters"])
    model = load_retrieval_config(RETRIEVAL_FILE).embedder.model
    assert f'EMBEDDER = "{model}"' in CELLS["parameters"]


def test_no_keys_and_the_dataset_is_private() -> None:
    text = "\n".join(CELLS.values())
    assert not re.search(r"hf_[A-Za-z0-9]{8}|sk-[a-z]{3}|api[_-]?key|get_secret", text, re.I)
    assert "**private** dataset" in CELLS["intro"]


class FakeKaggle:
    """Stands in for the shell; `corpus embed` and `corpus eval` leave the files they would."""

    def __init__(self, tmp_path: Path) -> None:
        self.repo, self.input, self.out = (tmp_path / n for n in ("repo", "input", "out"))
        for folder in (self.repo, self.input, self.out):
            folder.mkdir()
        self.commands: list[str] = []

    def add_passages(self, dataset: str) -> None:
        folder = self.input / "datasets" / dataset
        folder.mkdir(parents=True)
        (folder / "chunks.jsonl").write_text('{"text": "rahasia"}\n' * 3, encoding="utf-8")

    def sh(self, command: str, cwd: Path | None = None) -> None:
        self.commands.append(command)
        if command.endswith("corpus embed"):
            assert (self.repo / "data" / "corpus" / CHUNKS_FILE).is_file()
            self._write(self.repo / "data" / "corpus" / VECTORS_FILE)
        elif "corpus eval" in command:
            self._write(self.repo / command.split("--out ")[1] / "report.md")

    @staticmethod
    def _write(path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"isi")

    def run(self, *cell_ids: str) -> dict[str, Any]:
        scope: dict[str, Any] = {}
        exec(CELLS["parameters"], scope)
        scope |= {"sh": self.sh, "REPO": self.repo, "INPUT": self.input, "OUT": self.out}
        for cell_id in cell_ids:
            exec(CELLS[cell_id], scope)
        return scope


def test_output_holds_the_vectors_and_the_report_but_no_text(tmp_path: Path) -> None:
    kaggle = FakeKaggle(tmp_path)
    kaggle.add_passages("indoground-passages")
    kaggle.run("passages", "embed", "result")
    kinds = ["ollama pull bge-m3", "corpus embed", "ollama ps", "corpus eval"]
    assert all(kind in c for kind, c in zip(kinds, kaggle.commands, strict=True))
    with zipfile.ZipFile(kaggle.out / "corpus-index.zip") as archive:
        assert archive.namelist() == [
            f"data/corpus/{VECTORS_FILE.as_posix()}",
            "reports/retrieval/report.md",
        ]


@pytest.mark.parametrize("datasets", [(), ("satu", "dua")])
def test_needs_exactly_one_passages_file(tmp_path: Path, datasets: tuple[str, ...]) -> None:
    kaggle = FakeKaggle(tmp_path)
    for name in datasets:
        kaggle.add_passages(name)
    with pytest.raises(RuntimeError, match=f"found {len(datasets)}"):
        kaggle.run("passages")
    assert not (kaggle.repo / "data").exists()
