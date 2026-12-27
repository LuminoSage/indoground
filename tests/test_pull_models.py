"""scripts/pull_models.sh against a fake `ollama` program: no network and no real models."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from indoground.paths import REPO_ROOT

SCRIPT = REPO_ROOT / "scripts" / "pull_models.sh"
CONTENT = b"pretend model weights"
DIGEST = hashlib.sha256(CONTENT).hexdigest()


def _find_bash() -> str | None:
    if os.name != "nt":
        return shutil.which("bash")
    # On Windows a bare `bash` can be WSL; use the one that ships with Git.
    git = shutil.which("git")
    folders = Path(git).resolve().parents if git else ()
    found = (folder / "bin" / "bash.exe" for folder in folders)
    return next((str(path) for path in found if path.is_file()), None)


BASH = _find_bash()
pytestmark = pytest.mark.skipif(BASH is None, reason="needs bash")


@pytest.fixture
def fake(tmp_path: Path) -> Path:
    """An `ollama` that logs its calls and reports a file under blobs/sha256-<digest>."""
    blob = tmp_path / "blobs" / f"sha256-{DIGEST}"
    blob.parent.mkdir()
    blob.write_bytes(CONTENT)
    (tmp_path / "ollama").write_text(
        "#!/usr/bin/env bash\n"
        f'echo "$@" >> "{(tmp_path / "calls").as_posix()}"\n'
        'if [ "$1" = pull ] && [ "$2" = missing ]; then echo "no such model" >&2; exit 1; fi\n'
        f'if [ "$1" = show ]; then echo "# FROM m"; echo "FROM {blob.as_posix()}"; fi\n',
        encoding="utf-8",
        newline="\n",
    )
    (tmp_path / "ollama").chmod(0o755)
    return tmp_path


def _run(fake: Path, config_text: str, *options: str) -> subprocess.CompletedProcess[str]:
    config = fake / "system.yaml"
    config.write_text(config_text, encoding="utf-8", newline="\n")
    return subprocess.run(
        [str(BASH), SCRIPT.as_posix(), *options, config.as_posix()],
        env=os.environ | {"OLLAMA": (fake / "ollama").as_posix()},
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def test_prints_the_verified_hash(fake: Path) -> None:
    done = _run(fake, "system_id: s\nmodel: hf.co/a/b-GGUF:Q8_0   # pinned\n")
    assert done.returncode == 0, done.stderr
    assert f"  model_file_sha256: {DIGEST}\n" in done.stdout
    assert "file hash verified" in done.stdout and "no sha256 in the config" in done.stdout
    calls = (fake / "calls").read_text(encoding="utf-8").splitlines()
    assert calls == ["pull hf.co/a/b-GGUF:Q8_0", "show --modelfile hf.co/a/b-GGUF:Q8_0"]


def test_accepts_a_file_that_matches_the_config(fake: Path) -> None:
    done = _run(fake, f"#   LFS sha256   {DIGEST}\nmodel: m\nmodel_file_sha256: null\n")
    assert done.returncode == 0, done.stderr
    assert "matches the sha256 in the config" in done.stdout


def test_rejects_a_file_other_than_the_pinned_one(fake: Path) -> None:
    done = _run(fake, f"model: m\nmodel_file_sha256: {'0' * 64}\n")
    assert done.returncode == 1 and "not the one in" in done.stderr
    assert "model_file_sha256:" not in done.stdout


def test_detects_a_damaged_file_unless_told_not_to(fake: Path) -> None:
    (fake / "blobs" / f"sha256-{DIGEST}").write_bytes(b"truncated")
    assert "damaged model file" in _run(fake, "model: m\n").stderr
    assert _run(fake, "model: m\n", "--no-verify").returncode == 0


@pytest.mark.parametrize(
    ("config", "message"),
    [("model: missing\n", "no such model"), ("system_id: s\n", "no model in")],
)
def test_failures_stop_the_script(fake: Path, config: str, message: str) -> None:
    done = _run(fake, config)
    assert done.returncode == 1 and message in done.stderr
