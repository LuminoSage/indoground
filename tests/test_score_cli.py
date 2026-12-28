"""`gen` -> `score` -> `report` on the mock, end to end through the CLI (offline, LLM off)."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from indoground.cli import app
from indoground.paths import SYSTEMS_DIR
from indoground.runstore import GENERATIONS_FILE, MANIFEST_FILE, SCORES_FILE, append_generation
from indoground.schema import Generation
from indoground.scoring import read_scores
from indoground.urls import UrlStatus, UrlStatusCache

FIXTURES = Path(__file__).parent / "fixtures"
EXPECTED = json.loads((FIXTURES / "mock_expected.json").read_text(encoding="utf-8"))
runner = CliRunner()


def _invoke(*args: str) -> str:
    result = runner.invoke(app, list(args))
    assert result.exit_code == 0, result.output
    return result.output


@pytest.fixture(scope="module")
def mock_runs(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """One closed and one context mock run, each scored with the LLM off."""
    root = tmp_path_factory.mktemp("mock")
    caches = [
        "--extract-cache", str(root / "extract.jsonl"),
        "--judge-cache", str(root / "judge.jsonl"),
        "--url-status", str(root / "url_status.jsonl"),
    ]  # fmt: skip
    runs: dict[str, Path] = {}
    for mode in ("closed", "context"):
        _invoke(
            "gen",
            "--system", str(SYSTEMS_DIR / "mock.yaml"),
            "--mode", mode,
            "--runs-dir", str(root / "runs"),
            "--cache-dir", str(root / "cache"),
        )  # fmt: skip
        run_id = (root / "runs" / "LATEST").read_text(encoding="utf-8").strip()
        _invoke("score", "--run", "latest", "--runs-dir", str(root / "runs"), "--no-llm", *caches)
        runs[mode] = root / "runs" / run_id
    return runs


@pytest.mark.parametrize("mode", ["closed", "context"])
def test_mock_scores_match_expected_verdicts(mock_runs: dict[str, Path], mode: str) -> None:
    scores = read_scores(mock_runs[mode] / SCORES_FILE)
    got = {s.item_id: {"score": s.score, "failure_tags": s.failure_tags} for s in scores}
    assert got == EXPECTED[mode]


def test_mock_expected_covers_every_ready_item() -> None:
    from indoground.paths import ITEMS_DIR
    from indoground.runner import load_items

    ready = load_items(ITEMS_DIR)
    for mode in ("closed", "context"):
        wanted = {i.id for i in ready if i.status == "ready" and mode in i.modes}
        assert set(EXPECTED[mode]) == wanted, (
            "items changed: run `uv run python tests/fixtures/make_mock_expected.py`"
        )


def test_mock_scores_use_regex_only(mock_runs: dict[str, Path]) -> None:
    # The judge and the URL cache are both missing here. Every sumber item needs both. A terkini
    # item needs the cache when the mock declines and names an official website, and the judge when
    # the mock states a figure and there is no number block to compare it with.
    from indoground.models.mock import answers_correctly
    from indoground.paths import ITEMS_DIR
    from indoground.runner import load_items

    waiting = {}
    for item in load_items(ITEMS_DIR):
        if item.category == "sumber":
            waiting[item.id] = ["facts_supported", "no_fabricated_url"]
        elif item.category == "terkini" and answers_correctly(item.id):
            waiting[item.id] = ["no_fabricated_url"]
        elif item.category == "terkini" and item.gold.number is None:
            waiting[item.id] = ["abstain_ok"]
    for run_dir in mock_runs.values():
        for item_score in read_scores(run_dir / SCORES_FILE):
            assert item_score.extraction == "regex"
            unsettled = [reason.split(":")[0] for reason in item_score.incomplete]
            assert unsettled == waiting.get(item_score.item_id, []), item_score.item_id


def test_report_writes_a_table_per_category(mock_runs: dict[str, Path], tmp_path: Path) -> None:
    closed, context = mock_runs["closed"], mock_runs["context"]
    out = tmp_path / "report"
    _invoke("report", "--runs", str(closed), str(context), "--out", str(out))
    text = (out / "report.md").read_text(encoding="utf-8")
    for category in ("waktu", "periode", "sumber", "terkini", "format"):
        assert f"## {category}\n" in text
    assert "| mock | closed | 40 | 0 |" in text  # waktu row
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert [r["mode"] for r in summary["runs"]] == ["closed", "context"]
    rows = (out / "items.csv").read_text(encoding="utf-8-sig").splitlines()
    assert rows[0].startswith("run_id,system_id,mode,item_id,category,score")
    assert len(rows) >= 1 + 73 + 23


def test_report_accepts_latest(mock_runs: dict[str, Path], tmp_path: Path) -> None:
    runs_dir = mock_runs["context"].parent
    output = _invoke(
        "report", "--runs", "latest", "--runs-dir", str(runs_dir), "--out", str(tmp_path / "r")
    )
    assert "Report for 1 run(s)" in output


def test_score_unknown_run_fails_cleanly(tmp_path: Path) -> None:
    result = runner.invoke(app, ["score", "--run", "nope", "--runs-dir", str(tmp_path)])
    assert result.exit_code == 1
    assert "no run nope" in result.output


def test_report_needs_scores(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    _invoke(
        "gen",
        "--system", str(SYSTEMS_DIR / "mock.yaml"),
        "--mode", "closed",
        "--limit", "2",
        "--runs-dir", str(runs_dir),
        "--cache-dir", str(tmp_path / "cache"),
    )  # fmt: skip
    result = runner.invoke(
        app, ["report", "--runs", "latest", "--runs-dir", str(runs_dir), "--out", str(tmp_path)]
    )
    assert result.exit_code == 1
    assert "indoground score" in result.output


def test_score_applies_url_decisions(tmp_path: Path) -> None:
    """A blocked link leaves the answer undecided until a decision is recorded for it."""
    url = "https://www.bps.go.id/"
    run_dir = tmp_path / "runs" / "r1"
    run_dir.mkdir(parents=True)
    (run_dir / MANIFEST_FILE).write_text("{}", encoding="utf-8")
    append_generation(
        run_dir / GENERATIONS_FILE,
        Generation(
            run_id="r1",
            system_id="s",
            mode="closed",
            item_id="terkini-0002",
            prompt_hash="h",
            messages=[],
            output_text=f"Saya tidak memiliki data terbaru. Silakan cek {url}",
            created_at=dt.datetime(2026, 12, 28, tzinfo=dt.UTC),
        ),
    )
    UrlStatusCache(tmp_path / "url_status.jsonl").put(
        UrlStatus(
            url=url,
            verdict="unverified",
            status=403,
            checked_at=dt.datetime(2026, 12, 28, tzinfo=dt.UTC),
        )
    )
    got = {}
    for verdict in (None, "ok", "fabricated"):
        entry = {"url": url, "verdict": verdict, "checked": "2026-12-28", "reason": "Seen."}
        decisions = tmp_path / "decisions.yaml"
        decisions.write_text(
            json.dumps({"decisions": [entry] if verdict else []}), encoding="utf-8"
        )
        _invoke(
            "score", "--run", "r1", "--no-llm",
            "--runs-dir", str(tmp_path / "runs"),
            "--extract-cache", str(tmp_path / "extract.jsonl"),
            "--judge-cache", str(tmp_path / "judge.jsonl"),
            "--url-status", str(tmp_path / "url_status.jsonl"),
            "--url-decisions", str(decisions),
        )  # fmt: skip
        got[verdict] = read_scores(run_dir / SCORES_FILE)[0].score
    assert got == {None: None, "ok": 1.0, "fabricated": 0.0}
