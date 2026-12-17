"""Report building (SPEC 13) on hand-made scores."""

from __future__ import annotations

import csv
import datetime as dt
from pathlib import Path

from indoground.report import RunData, build_summary, render_markdown, write_report
from indoground.schema import CheckResult, ItemScore

TODAY = dt.date(2026, 12, 17)


def _score(run: str, item: str, value: float | None, *tags: str) -> ItemScore:
    category = item.split("-")[0]
    return ItemScore(
        run_id=run,
        item_id=item,
        category=category,  # type: ignore[arg-type]
        score=value,
        checks=[CheckResult(name="x", status="pass" if value == 1 else "fail")],
        failure_tags=list(tags),
        incomplete=[] if value is not None else ["no_fabricated_url: URL not checked yet"],
    )


def _runs() -> list[RunData]:
    a = RunData(
        "run-a",
        "sys-a",
        "closed",
        [
            _score("run-a", "waktu-0001", 1.0),
            _score("run-a", "waktu-0002", 0.0, "utc_as_local"),
            _score("run-a", "format-0001", 1.0),
            _score("run-a", "sumber-0001", None),
        ],
        {"waktu-0001": "Sekarang pukul 17.30 WIT,\nRabu."},
    )
    b = RunData(
        "run-b",
        "sys-b",
        "closed",
        [_score("run-b", "waktu-0001", 0.0, "wrong_time"), _score("run-b", "waktu-0002", 0.0)],
        {},
    )
    return [a, b]


def test_summary_counts_and_leaves_out_incomplete() -> None:
    summary = build_summary(_runs(), TODAY)
    run_a = summary["runs"][0]
    assert (run_a["items"], run_a["scored"], run_a["incomplete"]) == (4, 3, 1)
    assert run_a["incomplete_reasons"] == {"no_fabricated_url": 1}
    waktu = run_a["categories"]["waktu"]
    assert waktu["accuracy"]["value"] == 0.5
    assert waktu["failure_tags"] == {"utc_as_local": 1}
    assert run_a["categories"]["sumber"]["accuracy"] is None
    # Macro over the categories with scored items: (0.5 + 1.0) / 2
    assert run_a["overall"]["value"] == 0.75


def test_paired_differences_use_shared_items() -> None:
    summary = build_summary(_runs(), TODAY)
    (pair,) = summary["paired"]
    assert (pair["category"], pair["a"], pair["b"], pair["n"]) == ("waktu", "run-a", "run-b", 2)
    assert pair["value"] == 0.5


def test_markdown_has_every_category_and_sections() -> None:
    text = render_markdown(build_summary(_runs(), TODAY))
    for heading in ("## Runs", "## waktu", "## periode", "## sumber", "## terkini", "## format"):
        assert heading in text
    assert "| sys-a | closed | 2 | 0 | 50.0% |" in text
    assert (
        "## Paired differences" in text
        and "| waktu | sys-a / closed | sys-b / closed | 2 |" in text
    )
    assert "## Incomplete items" in text and "no_fabricated_url 1" in text
    assert "No items in this category in these runs." in text  # periode


def test_write_report_files(tmp_path: Path) -> None:
    paths = write_report(_runs(), tmp_path / "out", TODAY)
    assert [p.name for p in paths] == ["summary.json", "report.md", "items.csv"]
    with paths[2].open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 6
    first = rows[0]
    assert first["item_id"] == "format-0001" and first["score"] == "1.0"
    multiline = next(r for r in rows if r["item_id"] == "waktu-0001" and r["run_id"] == "run-a")
    assert multiline["output_text"] == "Sekarang pukul 17.30 WIT,\nRabu."
    incomplete = next(r for r in rows if r["item_id"] == "sumber-0001")
    assert incomplete["score"] == "" and "not checked" in incomplete["incomplete"]
