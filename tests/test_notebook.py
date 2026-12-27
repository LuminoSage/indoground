"""notebooks/kaggle_generate.ipynb: structure, step order, pins, and the run loop with fakes.

The notebook itself only runs on Kaggle. These tests read its cells and execute the run loop
with every shell command recorded instead of run.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from indoground.paths import REPO_ROOT, SYSTEMS_DIR

NOTEBOOK = json.loads(
    (REPO_ROOT / "notebooks" / "kaggle_generate.ipynb").read_text(encoding="utf-8")
)
CODE = {c["id"]: "".join(c["source"]) for c in NOTEBOOK["cells"] if c["cell_type"] == "code"}
ALL_TEXT = "\n".join("".join(c["source"]) for c in NOTEBOOK["cells"])


def _parameters() -> dict[str, Any]:
    scope: dict[str, Any] = {}
    exec(CODE["parameters"], scope)
    return scope


def test_is_clean_nbformat_4() -> None:
    assert (NOTEBOOK["nbformat"], NOTEBOOK["nbformat_minor"]) == (4, 5)
    ids = [c["id"] for c in NOTEBOOK["cells"]]
    assert len(ids) == len(set(ids))
    for cell in NOTEBOOK["cells"]:
        if cell["cell_type"] == "code":
            assert cell["outputs"] == [] and cell["execution_count"] is None


@pytest.mark.parametrize("cell_id", CODE)
def test_code_cells_compile(cell_id: str) -> None:
    compile(CODE[cell_id], cell_id, "exec")


def test_steps_follow_the_spec_order() -> None:
    code = "\n".join(CODE.values())
    steps = [
        'sh("nvidia-smi")',
        "git clone",
        "uv sync --frozen",
        "install -y -qq zstd",
        "ollama.com/install.sh",
        '"ollama", "serve"',
        "scripts/pull_models.sh",
        "sanity --system",
        "manifests.append(generate(",
    ]
    positions = [code.index(step) for step in steps]
    assert positions == sorted(positions)


def test_parameters_name_real_configs_and_a_short_trial() -> None:
    parameters = _parameters()
    assert parameters["SYSTEMS"] == ["sahabat9b_q8", "gemma2_9b_q8", "sealion3_9b_q8"]
    assert all((SYSTEMS_DIR / f"{name}.yaml").is_file() for name in parameters["SYSTEMS"])
    assert parameters["MODES"] == ["closed", "context"]
    assert parameters["LIMIT"] == 5
    for name in ("OLLAMA_VERSION", "UV_VERSION"):
        assert re.fullmatch(r"\d+\.\d+\.\d+", parameters[name])


def test_code_cell_updates_an_existing_clone_to_the_newest_commit(tmp_path: Path) -> None:
    kaggle = FakeKaggle(tmp_path)
    kaggle.repo.mkdir()
    kaggle.run("repo")
    assert not any("git clone" in c for c in kaggle.commands)
    update = next(c for c in kaggle.commands if "git fetch" in c)
    # Checking out plain `main` first would keep the commit of the first clone.
    assert update.index("--detach origin/main") < update.index("git checkout -q main")


def test_no_keys_or_tokens() -> None:
    assert not re.search(r"hf_[A-Za-z0-9]{8}|sk-[a-z]{3}|api[_-]?key|get_secret", ALL_TEXT, re.I)


# --- The run loop ---------------------------------------------------------------------------


class FakeKaggle:
    """Records commands; `gen` writes a manifest, with `errors` items failing on the first try."""

    def __init__(self, tmp_path: Path, errors: int = 0, fixed_by_retry: bool = True) -> None:
        self.commands: list[str] = []
        self.errors, self.fixed_by_retry = errors, fixed_by_retry
        self.repo, self.out = tmp_path / "repo", tmp_path / "out"

    def sh(self, command: str, cwd: Path | None = None) -> None:
        self.commands.append(command)
        if " gen " not in command:
            return
        name = re.search(r"systems/(\w+)\.yaml --mode (\w+)", command)
        assert name is not None
        run_id = f"{name[1]}-{name[2]}"
        retry = "--run-id" in command
        errors = 0 if retry and self.fixed_by_retry else self.errors
        folder = self.repo / "runs" / run_id
        folder.mkdir(parents=True, exist_ok=True)
        (self.repo / "runs" / "LATEST").write_text(run_id + "\n")
        manifest = {
            "run_id": run_id,
            "system": {"system_id": name[1]},
            "model_file": f"model-of-{name[1]}",
            "model_sha256": "ab" * 32,
            "counts": {"selected": 5, "errors": errors},
        }
        (folder / "manifest.json").write_text(json.dumps(manifest))

    def run(self, *cell_ids: str, **parameters: Any) -> dict[str, Any]:
        scope = _parameters() | {
            "json": json,
            "sh": self.sh,
            "ollama_get": lambda path: {"models": [{"name": "m", "size": 10, "size_vram": 10}]},
            "REPO": self.repo,
            "OUT": self.out,
        }
        scope |= parameters
        for cell_id in cell_ids:
            exec(CODE[cell_id], scope)
        return scope


def test_run_loop_handles_one_model_at_a_time(tmp_path: Path) -> None:
    kaggle = FakeKaggle(tmp_path)
    kaggle.run("run", "summary", SYSTEMS=["sahabat9b_q8", "gemma2_9b_q8"])
    first = [c for c in kaggle.commands if "sahabat9b" in c]
    kinds = ["pull_models", "sanity", "--mode closed", "runs pack", "--mode context", "runs pack"]
    assert len(first) == len(kinds) + 1  # plus the removal
    assert all(kind in command for kind, command in zip(kinds, first, strict=False))
    assert first[-1] == "ollama rm model-of-sahabat9b_q8"
    assert kaggle.commands[: len(first)] == first  # finished before the next model starts
    assert all("--limit 5" in c for c in kaggle.commands if " gen " in c)
    assert first[3].endswith("/out/sahabat9b_q8-closed.zip")


def test_full_run_has_no_limit(tmp_path: Path) -> None:
    kaggle = FakeKaggle(tmp_path)
    kaggle.run("run", SYSTEMS=["gemma2_9b_q8"], LIMIT=None, KEEP_MODELS=True)
    assert not any("--limit" in c or "ollama rm" in c for c in kaggle.commands)


def test_errors_get_one_resume_pass(tmp_path: Path) -> None:
    kaggle = FakeKaggle(tmp_path, errors=2)
    kaggle.run("run", "summary", SYSTEMS=["gemma2_9b_q8"], MODES=["closed"])
    gens = [c for c in kaggle.commands if " gen " in c]
    assert len(gens) == 2 and "--run-id gemma2_9b_q8-closed" in gens[1]


def test_summary_fails_when_errors_remain(tmp_path: Path) -> None:
    kaggle = FakeKaggle(tmp_path, errors=2, fixed_by_retry=False)
    with pytest.raises(RuntimeError, match="not usable as a baseline: gemma2_9b_q8-closed"):
        kaggle.run("run", "summary", SYSTEMS=["gemma2_9b_q8"], MODES=["closed"])
    assert any("runs pack" in c for c in kaggle.commands)  # the outputs are still saved
