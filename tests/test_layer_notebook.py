"""notebooks/kaggle_layer.ipynb: structure, pins, and its own cells with the shell recorded."""

from __future__ import annotations

import json
import re
import shutil
import time
import zipfile
from pathlib import Path
from typing import Any

import pytest

from indoground.corpus.build import CHUNKS_FILE, VECTORS_FILE
from indoground.paths import LAYERS_DIR, REPO_ROOT, SYSTEMS_DIR


def _cells(name: str) -> dict[str, str]:
    notebook = json.loads((REPO_ROOT / "notebooks" / name).read_text(encoding="utf-8"))
    for cell in notebook["cells"]:
        if cell["cell_type"] == "code":
            assert cell["outputs"] == [] and cell["execution_count"] is None
    return {c["id"]: "".join(c["source"]) for c in notebook["cells"]}


CELLS = _cells("kaggle_layer.ipynb")
GENERATE = _cells("kaggle_generate.ipynb")
INDEX = _cells("kaggle_index.ipynb")
SHARED = ("helpers", "gpu", "repo", "ollama-install", "ollama-serve")
OWN = ("parameters", "vectors", "checker", "questions", "run", "summary")
HELDOUT, KNOWN = "data/heldout", "data/items"
INDEX_EMBEDDER = re.search(r'EMBEDDER = "(.+?)"', INDEX["parameters"])[1]


def _parameters() -> dict[str, Any]:
    scope: dict[str, Any] = {}
    exec(CELLS["parameters"], scope)
    return scope


@pytest.mark.parametrize("cell_id", (*SHARED, "passages", *OWN))
def test_code_cells_compile(cell_id: str) -> None:
    compile(CELLS[cell_id], cell_id, "exec")


def test_setup_is_the_same_as_in_the_other_notebooks() -> None:
    assert all(CELLS[cell_id] == GENERATE[cell_id] for cell_id in SHARED)
    assert CELLS["passages"] == INDEX["passages"]
    pin = re.compile(r'(?:OLLAMA|UV)_VERSION = "([\d.]+)"')
    assert len(pin.findall(CELLS["parameters"])) == 2
    assert pin.findall(CELLS["parameters"]) == pin.findall(GENERATE["parameters"])


def test_parameters_name_real_configs_and_a_short_trial() -> None:
    parameters = _parameters()
    assert parameters["SYSTEMS"] == ["sahabat9b_q8", "gemma2_9b_q8", "sealion3_9b_q8"]
    # The model alone and both layers on the new questions; the old ones only where no run exists.
    setups = {HELDOUT: ["base", "full", "full_v2"], KNOWN: ["full_v2"]}
    assert parameters["SETUPS"] == setups
    assert all((SYSTEMS_DIR / f"{name}.yaml").is_file() for name in parameters["SYSTEMS"])
    assert all((LAYERS_DIR / f"{s}.yaml").is_file() for names in setups.values() for s in names)
    assert all((REPO_ROOT / folder).is_dir() for folder in setups)
    assert parameters["EMBEDDER"] == INDEX_EMBEDDER
    assert parameters["TRIAL"] == 3 and parameters["CATEGORY"] is None
    assert re.fullmatch(r"[0-9a-f]{64}", parameters["PASSAGES_SHA256"])


def test_the_cheap_checks_come_before_the_models() -> None:
    order = [i for i in CELLS if i in (*SHARED, "passages", *OWN)]
    assert order == [
        *("parameters", "helpers", "gpu", "repo", "passages", "vectors", "checker"),
        *("ollama-install", "ollama-serve", "questions", "run", "summary"),
    ]


def test_no_keys_and_the_dataset_is_private() -> None:
    text = "\n".join(CELLS.values())
    assert not re.search(r"hf_[A-Za-z0-9]{8}|sk-[a-z]{3}|api[_-]?key|get_secret", text, re.I)
    assert "**private** dataset" in CELLS["intro"]


class FakeKaggle:
    """Stands in for the shell; `gen` leaves the files of a run."""

    def __init__(self, tmp_path: Path, errors: int = 0, fixed_by_retry: bool = True) -> None:
        self.errors, self.fixed_by_retry = errors, fixed_by_retry
        self.repo, self.input, self.out = (tmp_path / n for n in ("repo", "input", "out"))
        for folder in (self.repo, self.input, self.out):
            folder.mkdir()
        self.commands: list[str] = []

    def sh(self, command: str, cwd: Path | None = None) -> None:
        self.commands.append(command)
        if " gen " not in command:
            return
        pattern = (
            r"systems/(\w+)\.yaml --mode layer --layer configs/layer/(\w+)\.yaml --items \S+/(\w+)"
        )
        name = re.search(pattern, command)
        assert name is not None
        run_id = f"{name[1]}-{name[2]}-{name[3]}"
        fixed = "--run-id" in command and self.fixed_by_retry
        folder = self.repo / "runs" / run_id
        folder.mkdir(parents=True, exist_ok=True)
        (self.repo / "runs" / "LATEST").write_text(run_id + "\n")
        manifest = {
            "run_id": run_id,
            "system": {"system_id": name[1]},
            "model_file": f"model-of-{name[1]}",
            "model_sha256": "ab" * 32,
            "counts": {"selected": 2, "errors": 0 if fixed else self.errors},
        }
        (folder / "manifest.json").write_text(json.dumps(manifest))
        rows = [
            {"item_id": "waktu-0001", "output_text": "17.30 WIT", "trace": {"attempts": [1, 2]}},
            {"item_id": "waktu-0002", "output_text": "WIB", "trace": None},
        ]
        (folder / "generations.jsonl").write_text("\n".join(json.dumps(row) for row in rows))

    def run(self, *cell_ids: str, **parameters: Any) -> dict[str, Any]:
        scope = _parameters() | {
            "json": json,
            "time": time,
            "shutil": shutil,
            "sh": self.sh,
            "ollama_get": lambda path: {"models": [{"name": "m", "size": 10, "size_vram": 10}]},
            "REPO": self.repo,
            "INPUT": self.input,
            "OUT": self.out,
        }
        scope |= parameters
        for cell_id in cell_ids:
            exec(CELLS[cell_id], scope)
        return scope

    def gens(self) -> list[str]:
        return [c for c in self.commands if " gen " in c]


# --- The library ----------------------------------------------------------------------------

INSIDE = f"data/corpus/{VECTORS_FILE.as_posix()}"


def _add_library(kaggle: FakeKaggle, zipped: bool = True) -> None:
    (kaggle.input / "passages").mkdir()
    (kaggle.input / "passages" / CHUNKS_FILE).write_text('{"text": "a"}\n', encoding="utf-8")
    index = kaggle.input / "index"
    index.mkdir()
    if zipped:
        with zipfile.ZipFile(index / "corpus-index.zip", "w") as archive:
            archive.writestr(INSIDE, b"vektor")
            archive.writestr("reports/retrieval/report.md", "x")
    else:
        path = index / "corpus-index.zip" / INSIDE
        path.parent.mkdir(parents=True)
        path.write_bytes(b"vektor")


def _add_questions(kaggle: FakeKaggle, status: str = "ready") -> None:
    for folder, name in ((KNOWN, "waktu-0001"), (HELDOUT, "terkini-5016")):
        (kaggle.repo / folder).mkdir(parents=True)
        row = {"id": name, "status": status if folder == HELDOUT else "ready"}
        (kaggle.repo / folder / "a.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")


@pytest.mark.parametrize("zipped", [True, False])
def test_library_is_copied_and_checked(tmp_path: Path, zipped: bool) -> None:
    kaggle = FakeKaggle(tmp_path)
    _add_library(kaggle, zipped)
    _add_questions(kaggle)
    scope = kaggle.run("passages", "vectors")
    assert (kaggle.repo / "data" / "corpus" / CHUNKS_FILE).is_file()
    assert (kaggle.repo / INSIDE).read_bytes() == b"vektor"
    assert not (kaggle.repo / "reports").exists()
    check, *validated = kaggle.commands
    assert check.endswith(f"corpus check --sha256 {scope['PASSAGES_SHA256']}")
    assert [c.split("data validate ")[1] for c in validated] == [
        f"--items {HELDOUT}",
        f"--items {KNOWN}",
    ]


def test_a_question_that_nobody_verified_stops_the_notebook(tmp_path: Path) -> None:
    kaggle = FakeKaggle(tmp_path)
    _add_library(kaggle)
    _add_questions(kaggle, status="draft")
    with pytest.raises(RuntimeError, match="not verified yet: terkini-5016"):
        kaggle.run("passages", "vectors")


def test_every_question_gets_a_vector(tmp_path: Path) -> None:
    kaggle = FakeKaggle(tmp_path)
    kaggle.run("questions")
    pull, *rest = kaggle.commands
    assert pull.startswith("ollama pull bge-m3 ")
    assert [c.split(" corpus ")[1] for c in rest] == [
        f"{verb} --items {folder}" for folder in (HELDOUT, KNOWN) for verb in ("embed", "check")
    ]


def test_missing_vectors_say_what_to_add(tmp_path: Path) -> None:
    kaggle = FakeKaggle(tmp_path)
    with pytest.raises(RuntimeError, match=r"found 0.*corpus-index\.zip"):
        kaggle.run("vectors")


def test_checker_trial_keeps_its_scores(tmp_path: Path) -> None:
    kaggle = FakeKaggle(tmp_path)
    kaggle.run("checker")
    assert len(kaggle.commands) == 2
    for command, setup in zip(kaggle.commands, ("full", "full_v2"), strict=True):
        assert "verifier-trial --system configs/systems/sahabat9b_q8.yaml" in command
        assert f"--layer configs/layer/{setup}.yaml" in command
        assert command.endswith(f"/out/verifier-trial-{setup}.json")
        # The checker must not take graphics memory from the language model.
        assert command.startswith("CUDA_VISIBLE_DEVICES= uv run --frozen --extra layer ")


def test_every_setup_with_a_checker_is_tried_first(tmp_path: Path) -> None:
    kaggle = FakeKaggle(tmp_path)
    kaggle.run("checker", SETUPS={HELDOUT: ["base", "full_v3"], KNOWN: ["full_v3"]})
    (command,) = kaggle.commands
    assert "--layer configs/layer/full_v3.yaml" in command


# --- The run loop ---------------------------------------------------------------------------


def test_trial_asks_the_first_system_a_few_known_questions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    kaggle = FakeKaggle(tmp_path)
    kaggle.run("run", "summary")
    (gen,) = kaggle.gens()
    assert "sahabat9b" in gen and "layer/full_v2.yaml --items data/items --per-category 3" in gen
    assert not any(HELDOUT in command for command in kaggle.commands)
    shown = capsys.readouterr().out
    assert "TRIAL RUN" in shown and "17.30 WIT" in shown
    assert "sahabat9b_q8-full_v2-items, data/items: 2 items, 0 errors, 1 answered twice" in shown


def test_full_run_handles_one_model_at_a_time(tmp_path: Path) -> None:
    kaggle = FakeKaggle(tmp_path)
    kaggle.run("run", TRIAL=None)
    assert len(kaggle.gens()) == 12
    assert not any("--per-category" in c for c in kaggle.commands)
    second = [c for c in kaggle.commands if "gemma2_9b_q8" in c]
    kinds = ["pull_models", "sanity"]
    for setup, folder in (("base", HELDOUT), ("full", HELDOUT), ("full_v2", HELDOUT)):
        kinds += [f"layer/{setup}.yaml --items {folder}", "runs pack"]
    kinds += [f"layer/full_v2.yaml --items {KNOWN}", "runs pack"]
    assert all(kind in command for kind, command in zip(kinds, second, strict=False))
    assert second[-1] == "ollama rm model-of-gemma2_9b_q8"
    start = kaggle.commands.index(second[0])
    assert kaggle.commands[start : start + len(second)] == second


def test_known_questions_are_compared_with_the_published_answers(tmp_path: Path) -> None:
    kaggle = FakeKaggle(tmp_path)
    results = kaggle.repo / "results"
    for name in ("1-sahabat9b_q8-closed", "2-sahabat9b_q8-context", "3-gemma2_9b_q8-closed"):
        (results / "v0.1-baseline" / name).mkdir(parents=True)
    for name in ("4-sahabat9b_q8-layer-base", "5-sahabat9b_q8-layer-full"):
        (results / "v0.1-layer" / name).mkdir(parents=True)
    setups = {HELDOUT: ["base", "full_v2"], KNOWN: ["base", "full_v2"]}
    kaggle.run("run", TRIAL=None, SYSTEMS=["sahabat9b_q8"], SETUPS=setups)
    same = [c.split(" runs same ")[1] for c in kaggle.commands if " runs same " in c]
    folder = "results/v0.1-baseline"
    assert same == [
        f"sahabat9b_q8-base-items {folder}/1-sahabat9b_q8-closed {folder}/2-sahabat9b_q8-context",
        "sahabat9b_q8-full_v2-items results/v0.1-layer/5-sahabat9b_q8-layer-full",
    ]


def test_one_category_of_the_known_questions(tmp_path: Path) -> None:
    """The trial of layer 0.3: company questions only, next to the published answers of 0.2."""
    kaggle = FakeKaggle(tmp_path)
    for name in ("v0.2-layer/1-goto27b_q4-layer-base", "v0.2-layer-27b/2-goto27b_q4-layer-full_v2"):
        (kaggle.repo / "results" / name).mkdir(parents=True)
    setups = {HELDOUT: ["full_v3"], KNOWN: ["full_v3"]}
    kaggle.run("run", TRIAL=None, CATEGORY="periode", SYSTEMS=["goto27b_q4"], SETUPS=setups)
    assert [c.split("--items ")[1] for c in kaggle.gens()] == [
        f"{HELDOUT} --category periode",
        f"{KNOWN} --category periode",
    ]
    (same,) = [c.split(" runs same ")[1] for c in kaggle.commands if " runs same " in c]
    earlier = "results/v0.2-layer-27b/2-goto27b_q4-layer-full_v2"
    assert same == f"goto27b_q4-full_v3-items {earlier}"


def test_errors_get_one_resume_pass_and_then_fail(tmp_path: Path) -> None:
    one = {"SYSTEMS": ["gemma2_9b_q8"], "SETUPS": {KNOWN: ["base"]}}
    (tmp_path / "a").mkdir()
    kaggle = FakeKaggle(tmp_path / "a", errors=2)
    kaggle.run("run", "summary", **one)
    assert len(kaggle.gens()) == 2 and "--run-id gemma2_9b_q8-base-items" in kaggle.gens()[1]
    (tmp_path / "b").mkdir()
    broken = FakeKaggle(tmp_path / "b", errors=2, fixed_by_retry=False)
    with pytest.raises(RuntimeError, match="not usable: gemma2_9b_q8-base-items"):
        broken.run("run", "summary", **one)
    assert any("runs pack" in c for c in broken.commands)  # the outputs are still saved


def test_published_runs_have_the_names_the_notebook_looks_for() -> None:
    names = [path.name for path in (REPO_ROOT / "results" / "v0.1-baseline").iterdir()]
    layer = [path.name for path in (REPO_ROOT / "results" / "v0.1-layer").iterdir()]
    for config in _parameters()["SYSTEMS"]:
        text = (SYSTEMS_DIR / f"{config}.yaml").read_text(encoding="utf-8")
        system_id = re.search(r"^system_id: (\S+)", text, re.M)[1]
        assert sorted(n.split(f"-{system_id}-")[1] for n in names if f"-{system_id}-" in n) == [
            "closed",
            "context",
        ]
        assert sum(n.endswith(f"-{system_id}-layer-full") for n in layer) == 1
    newer = [p.name for p in (REPO_ROOT / "results").glob("v0.2-layer*/*-layer-full_v2")]
    assert len(newer) == 10  # five models, on both sets of questions
