"""`indoground gen` and `indoground runs` from the command line."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

from typer.testing import CliRunner

from indoground.cli import app
from indoground.paths import ITEMS_DIR, SYSTEMS_DIR

runner = CliRunner()
MOCK = str(SYSTEMS_DIR / "mock.yaml")


def _gen(tmp_path: Path, *extra: str) -> tuple[int, str]:
    args = [
        "gen",
        "--system",
        MOCK,
        "--mode",
        "closed",
        "--items",
        str(ITEMS_DIR),
        "--runs-dir",
        str(tmp_path / "runs"),
        "--cache-dir",
        str(tmp_path / "cache"),
        *extra,
    ]
    result = runner.invoke(app, args)
    return result.exit_code, result.output


def test_gen_twice_writes_no_new_generations(tmp_path: Path) -> None:
    code, out = _gen(tmp_path, "--limit", "10")
    assert code == 0, out
    assert "10 items, 10 new, 0 from cache" in out
    code, out = _gen(tmp_path, "--limit", "10")
    assert code == 0 and "10 items, 0 new, 10 from cache" in out


def test_gen_resume_latest(tmp_path: Path) -> None:
    _gen(tmp_path, "--limit", "3")
    code, out = _gen(tmp_path, "--limit", "3", "--run-id", "latest")
    assert code == 0 and "3 already in run" in out


def test_gen_rejects_bad_mode(tmp_path: Path) -> None:
    assert runner.invoke(app, ["gen", "--system", MOCK, "--mode", "chatty"]).exit_code == 2


def test_gen_rejects_unpinned_config(tmp_path: Path) -> None:
    config = tmp_path / "todo.yaml"
    config.write_text(
        "system_id: x\nadapter: ollama\nbase_url: http://h\nmodel: TODO\n", encoding="utf-8"
    )
    code, out = _gen(tmp_path, "--system", str(config))
    assert code == 1 and "TODO" in out


def test_pack_and_unpack_round_trip(tmp_path: Path) -> None:
    _gen(tmp_path, "--limit", "2")
    runs = tmp_path / "runs"
    run_id = (runs / "LATEST").read_text(encoding="utf-8").strip()
    archive = tmp_path / "packed.zip"
    result = runner.invoke(
        app, ["runs", "pack", "latest", "--out", str(archive), "--runs-dir", str(runs)]
    )
    assert result.exit_code == 0, result.output

    elsewhere = tmp_path / "laptop"
    result = runner.invoke(app, ["runs", "unpack", str(archive), "--runs-dir", str(elsewhere)])
    assert result.exit_code == 0, result.output
    for name in ("generations.jsonl", "manifest.json", "log.txt"):
        assert (elsewhere / run_id / name).read_bytes() == (runs / run_id / name).read_bytes()
    assert (elsewhere / "LATEST").read_text(encoding="utf-8").strip() == run_id

    again = runner.invoke(app, ["runs", "unpack", str(archive), "--runs-dir", str(elsewhere)])
    assert again.exit_code == 1 and "--force" in again.output
    forced = runner.invoke(
        app, ["runs", "unpack", str(archive), "--runs-dir", str(elsewhere), "--force"]
    )
    assert forced.exit_code == 0


def test_unpack_refuses_unsafe_archives(tmp_path: Path) -> None:
    for name, members in {
        "escape.zip": ["run-a/ok.txt", "../evil.txt"],
        "absolute.zip": ["/etc/evil.txt"],
        "two_runs.zip": ["run-a/x.txt", "run-b/y.txt"],
    }.items():
        path = tmp_path / name
        with zipfile.ZipFile(path, "w") as archive:
            for member in members:
                archive.writestr(member, "x")
        result = runner.invoke(
            app, ["runs", "unpack", str(path), "--runs-dir", str(tmp_path / "runs")]
        )
        assert result.exit_code == 1, name
    assert not (tmp_path / "evil.txt").exists()


def test_runs_same_counts_identical_answers(tmp_path: Path) -> None:
    ids = []
    for limit in ("3", "2"):
        code, out = _gen(tmp_path, "--limit", limit)
        assert code == 0
        ids.append((tmp_path / "runs" / "LATEST").read_text().strip())
    options = ["--runs-dir", str(tmp_path / "runs")]
    same = runner.invoke(app, ["runs", "same", *ids, *options])
    assert same.exit_code == 0 and same.output == "Same answer: 2 of 2 shared items\n"

    path = tmp_path / "runs" / ids[1] / "generations.jsonl"
    first, *rest = path.read_text(encoding="utf-8").splitlines()
    row = json.loads(first) | {"output_text": "lain"}
    path.write_text("\n".join([json.dumps(row), *rest]) + "\n", encoding="utf-8")
    changed = runner.invoke(app, ["runs", "same", *ids, *options])
    assert "Same answer: 1 of 2" in changed.output and row["item_id"] in changed.output
    assert runner.invoke(app, ["runs", "same", ids[0], "nope", *options]).exit_code == 1


def test_pack_missing_run(tmp_path: Path) -> None:
    result = runner.invoke(app, ["runs", "pack", "nope", "--runs-dir", str(tmp_path)])
    assert result.exit_code == 1
