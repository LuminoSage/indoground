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
LICENSE = b"pretend licence"
LICENSE_DIGEST = hashlib.sha256(LICENSE).hexdigest()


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


@pytest.fixture
def fake_hub(fake: Path) -> Path:
    """`fake`, but pulls fail like Ollama's bug 20912 until the licence file is in its store."""
    folder = fake.as_posix()
    script = (fake / "ollama").read_text(encoding="utf-8")
    (fake / "ollama").write_text(
        f'{script}if [ "$1" = pull ] && [ ! -e "{folder}/blobs/sha256-{LICENSE_DIGEST}" ]; then\n'
        '  echo "Error: http: no Location header in response" >&2; exit 1\n'
        "fi\n",
        encoding="utf-8",
        newline="\n",
    )
    (fake / "licence").write_bytes(LICENSE)
    (fake / "curl").write_text(
        "#!/usr/bin/env bash\n"
        f'echo "curl ${{@: -1}}" >> "{folder}/calls"\n'
        'case "${@: -1}" in\n'
        f'  */manifests/*) echo \'{{"layers":[{{"digest":"sha256:{DIGEST}"}},'
        f'{{"digest":"sha256:{LICENSE_DIGEST}"}}]}}\' ;;\n'
        '  *) while [ "$1" != -o ]; do shift; done; '
        f'cp "{folder}/licence" "$2" ;;\n'
        "esac\n",
        encoding="utf-8",
        newline="\n",
    )
    (fake / "curl").chmod(0o755)
    return fake


def _run(fake: Path, config_text: str, *options: str) -> subprocess.CompletedProcess[str]:
    config = fake / "system.yaml"
    config.write_text(config_text, encoding="utf-8", newline="\n")
    return subprocess.run(
        [str(BASH), SCRIPT.as_posix(), *options, config.as_posix()],
        env=os.environ
        | {
            "OLLAMA": (fake / "ollama").as_posix(),
            "OLLAMA_MODELS": fake.as_posix(),
            "CURL": (fake / "curl").as_posix(),  # exists only with fake_hub
        },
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


# --- Model files without a chat template -----------------------------------------------------

TEMPLATE = "configs/templates/gemma.modelfile"
NO_TEMPLATE = "TEMPLATE {{ .Prompt }}"  # what Ollama 0.40.22 shows for such a file


@pytest.fixture
def fake_bare(fake: Path) -> Path:
    """`fake`, but the file has no template until `ollama create` gives it one."""
    made, blob = f"{fake.as_posix()}/made", f"{fake.as_posix()}/blobs/sha256-{DIGEST}"
    (fake / "ollama").write_text(
        "#!/usr/bin/env bash\n"
        f'echo "${{@:1:2}}" >> "{fake.as_posix()}/calls"\n'
        f'if [ "$1" = create ]; then cp "$4" "{made}"; fi\n'
        f'if [ "$1" = show ] && [ -e "{made}" ]; then cat "{made}"; exit; fi\n'
        f'if [ "$1" = show ]; then echo "FROM {blob}"; echo "{NO_TEMPLATE}"; fi\n',
        encoding="utf-8",
        newline="\n",
    )
    return fake


def test_adds_the_chat_template_the_config_names(fake_bare: Path) -> None:
    done = _run(fake_bare, f"model: hf.co/a/b:Q4\nchat_template: {TEMPLATE}  # none inside\n")
    assert done.returncode == 0, done.stderr
    assert f"added the chat template {TEMPLATE}" in done.stdout
    assert f"  model_file_sha256: {DIGEST}\n" in done.stdout
    first, rest = (fake_bare / "made").read_text(encoding="utf-8").split("\n", 1)
    assert first == f"FROM {(fake_bare / 'blobs').as_posix()}/sha256-{DIGEST}"  # the pulled file
    assert rest == (REPO_ROOT / TEMPLATE).read_text(encoding="utf-8")
    # The name stays the same, so the runs and `ollama rm` need not know about it.
    calls = (fake_bare / "calls").read_text(encoding="utf-8").splitlines()
    assert calls == ["pull hf.co/a/b:Q4", "show --modelfile", "create hf.co/a/b:Q4"] + calls[1:2]


def test_a_model_without_a_chat_template_stops_the_script(fake_bare: Path) -> None:
    done = _run(fake_bare, "model: m\n")
    assert done.returncode == 1 and "m has no chat template" in done.stderr
    assert "model_file_sha256:" not in done.stdout


def test_never_adds_a_template_to_the_wrong_file(fake_bare: Path) -> None:
    text = f"model: m\nmodel_file_sha256: {'0' * 64}\nchat_template: {TEMPLATE}\n"
    done = _run(fake_bare, text)
    assert done.returncode == 1 and "not the one in" in done.stderr
    assert "create" not in (fake_bare / "calls").read_text(encoding="utf-8")


def test_a_template_file_that_is_missing_stops_the_script(fake_bare: Path) -> None:
    done = _run(fake_bare, "model: m\nchat_template: configs/templates/nope\n")
    assert done.returncode == 1 and "no file configs/templates/nope" in done.stderr


def test_a_failed_create_shows_why(fake_bare: Path) -> None:
    script = (fake_bare / "ollama").read_text(encoding="utf-8")
    broken = 'if [ "$1" = create ]; then echo "bad modelfile" >&2; exit 1; fi\n'
    text = script.replace("bash\n", f"bash\n{broken}", 1)
    (fake_bare / "ollama").write_text(text, encoding="utf-8", newline="\n")
    done = _run(fake_bare, f"model: m\nchat_template: {TEMPLATE}\n")
    assert done.returncode == 1 and "bad modelfile" in done.stderr
    assert "model_file_sha256:" not in done.stdout


# --- Small files that Ollama cannot fetch ----------------------------------------------------


def test_fetches_a_small_file_that_ollama_cannot(fake_hub: Path) -> None:
    done = _run(fake_hub, f"model: hf.co/a/b-GGUF:Q8_0\nmodel_file_sha256: {DIGEST}\n")
    assert done.returncode == 0, done.stderr
    assert f"fetched {LICENSE_DIGEST[:12]} directly" in done.stdout
    assert f"  model_file_sha256: {DIGEST}\n" in done.stdout
    assert (fake_hub / "blobs" / f"sha256-{LICENSE_DIGEST}").read_bytes() == LICENSE
    hub = "curl https://huggingface.co/v2/a/b-GGUF"
    assert (fake_hub / "calls").read_text(encoding="utf-8").splitlines() == [
        "pull hf.co/a/b-GGUF:Q8_0",
        f"{hub}/manifests/Q8_0",
        f"{hub}/blobs/sha256:{LICENSE_DIGEST}",  # the model file is there already
        "pull hf.co/a/b-GGUF:Q8_0",
        "show --modelfile hf.co/a/b-GGUF:Q8_0",
    ]


def test_never_stores_a_small_file_with_another_hash(fake_hub: Path) -> None:
    (fake_hub / "licence").write_bytes(b"something else")
    done = _run(fake_hub, "model: hf.co/a/b-GGUF:Q8_0\n")
    assert done.returncode == 1 and "damaged download" in done.stderr
    assert not (fake_hub / "blobs" / f"sha256-{LICENSE_DIGEST}").exists()


def test_does_not_fetch_files_for_models_outside_hugging_face(fake_hub: Path) -> None:
    done = _run(fake_hub, "model: gemma2:9b\n")
    assert done.returncode == 1 and "no Location header" in done.stderr
    assert "curl" not in (fake_hub / "calls").read_text(encoding="utf-8")
