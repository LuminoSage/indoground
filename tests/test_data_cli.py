"""`indoground data` commands, run against a temporary items folder."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from typer.testing import CliRunner

from indoground.cli import app
from indoground.io import read_items, sha256_file, write_items
from indoground.itemstore import category_file
from indoground.paths import SEED_FILE

runner = CliRunner()


def _run(*args: str) -> tuple[int, str]:
    result = runner.invoke(app, list(args))
    return result.exit_code, result.output


def _setup(items: Path) -> None:
    assert _run("data", "import-seed", "--items", str(items))[0] == 0
    assert _run("data", "generate", "--items", str(items))[0] == 0


def test_import_seed_adds_once_and_never_overwrites(tmp_path: Path) -> None:
    code, out = _run("data", "import-seed", "--items", str(tmp_path))
    assert code == 0 and "Added 13" in out

    terkini = category_file(tmp_path, "terkini")
    (draft,) = read_items(terkini)
    assert draft.created_on == dt.date.today()
    edited = draft.model_copy(update={"todo": "Krish is checking the Q3 report."})
    write_items(terkini, [edited])

    code, out = _run("data", "import-seed", "--items", str(tmp_path))
    assert code == 0 and "Added 0" in out and "Skipped 13" in out
    assert read_items(terkini)[0].todo == "Krish is checking the Q3 report."


def test_ready_seeds_get_no_created_on(tmp_path: Path) -> None:
    _run("data", "import-seed", "--items", str(tmp_path))
    for item in read_items(category_file(tmp_path, "waktu")):
        assert item.created_on is None


def test_generate_is_idempotent_and_keeps_other_items(tmp_path: Path) -> None:
    _setup(tmp_path)
    waktu = category_file(tmp_path, "waktu")
    before = {path.name: sha256_file(path) for path in tmp_path.glob("*.jsonl")}

    code, out = _run("data", "generate", "--items", str(tmp_path))
    assert code == 0 and "wrote 35, replaced 35" in out
    after = {path.name: sha256_file(path) for path in tmp_path.glob("*.jsonl")}
    assert before == after

    ids = [item.id for item in read_items(waktu)]
    assert ids[:5] == ["waktu-0001", "waktu-0002", "waktu-0003", "waktu-0004", "waktu-0005"]
    assert ids[5] == "waktu-1001" and len(ids) == 40


def test_generate_refuses_to_take_a_hand_written_id(tmp_path: Path) -> None:
    waktu = category_file(tmp_path, "waktu")
    seed = json.loads(SEED_FILE.read_text(encoding="utf-8").splitlines()[0])
    seed["id"] = "waktu-1001"
    waktu.write_text(json.dumps(seed, ensure_ascii=False) + "\n", encoding="utf-8")

    code, out = _run("data", "generate", "--category", "waktu", "--items", str(tmp_path))
    assert code == 1
    assert "waktu-1001" in out
    assert read_items(waktu)[0].question == seed["question"]


def test_generate_single_category(tmp_path: Path) -> None:
    code, out = _run("data", "generate", "--category", "format", "--items", str(tmp_path))
    assert code == 0 and "indoground.gen.format: wrote 30" in out
    assert [path.name for path in tmp_path.glob("*.jsonl")] == ["format.jsonl"]


def test_generate_unknown_category(tmp_path: Path) -> None:
    code, _ = _run("data", "generate", "--category", "cuaca", "--items", str(tmp_path))
    assert code == 2


def test_validate_and_stats(tmp_path: Path) -> None:
    _setup(tmp_path)
    code, out = _run("data", "validate", "--items", str(tmp_path))
    assert code == 0, out
    assert "OK: 98 items" in out

    code, out = _run("data", "stats", "--items", str(tmp_path))
    assert code == 0
    lines = {" ".join(line.split()) for line in out.splitlines()}
    for expected in (
        "Items: 98",
        "waktu 40",
        "format 33",
        "periode 23",
        "indoground.gen.waktu 35",
        "indoground.gen.format 30",
        "indoground.gen.periode_synthetic 20",
        "periode / synthetic 23",
        "draft 2",
    ):
        assert expected in lines, expected


def test_validate_reports_failures(tmp_path: Path) -> None:
    fixtures = Path(__file__).parent / "fixtures" / "validate"
    fixture = fixtures / "rule5_synthetic_doc_not_marked.jsonl"
    code, out = _run("data", "validate", "--items", str(fixture))
    assert code == 1
    assert "periode-0901" in out and "[rule5-synthetic]" in out and "FAILED" in out


def test_validate_missing_path(tmp_path: Path) -> None:
    code, _ = _run("data", "validate", "--items", str(tmp_path / "nope"))
    assert code == 1
