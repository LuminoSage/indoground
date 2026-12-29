"""The change from one layer setup to the others (SPEC 13), on hand-made scores."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from indoground.cli import app
from indoground.compare import MADE_UP, REAL, build_comparison, company_groups
from indoground.paths import ITEMS_DIR
from indoground.report import RunData, build_summary, render_markdown, write_report
from indoground.runner import load_items
from indoground.schema import CheckResult, ItemScore

TODAY = dt.date(2026, 12, 29)
GROUPS = {"periode-0001": MADE_UP, "periode-0002": MADE_UP, "periode-0003": REAL}


def run(
    system: str, setup: str | None, scores: dict[str, float | None], **tags: list[str]
) -> RunData:
    mode = "layer" if setup else "closed"
    run_id = f"{system}-{setup or mode}"
    rows = [
        ItemScore(
            run_id=run_id,
            item_id=item_id,
            category=item_id.split("-")[0],  # type: ignore[arg-type]
            score=value,
            checks=[CheckResult(name="x", status="pass" if value == 1 else "fail")],
            failure_tags=tags.get(item_id.replace("-", "_"), []),
            incomplete=[] if value is not None else ["judge: no answer"],
        )
        for item_id, value in scores.items()
    ]
    return RunData(run_id, system, mode, rows, {}, setup)


BASE = run(
    "sys-a",
    "base",
    {
        "waktu-0001": 0.0,
        "waktu-0002": 0.0,
        "waktu-0003": 1.0,
        "waktu-0004": 0.0,
        "periode-0001": 0.0,
        "periode-0002": 0.0,
        "periode-0003": 1.0,
        "sumber-0001": 0.5,
        "sumber-0002": 0.0,
    },
    waktu_0001=["wrong_time"],
    waktu_0002=["wrong_time", "utc_as_local"],
)
FULL = run(
    "sys-a",
    "full",
    {
        "waktu-0001": 1.0,
        "waktu-0002": 1.0,
        "waktu-0003": 0.0,
        "waktu-0004": 0.0,
        "periode-0001": 1.0,
        "periode-0002": 1.0,
        "periode-0003": 1.0,
        "sumber-0001": 1.0,
        "sumber-0002": None,
    },
    waktu_0003=["wrong_time"],
)


def changes(comparison: dict, system: int = 0, setup: int = 0) -> dict[str, dict]:
    return {r["name"]: r for r in comparison["systems"][system]["setups"][setup]["changes"]}


def test_change_per_category_on_the_items_both_scored() -> None:
    rows = changes(build_comparison([FULL, BASE], "base", GROUPS))  # any order
    waktu = rows["waktu"]
    assert (waktu["before"], waktu["after"], waktu["value"], waktu["n"]) == (0.25, 0.5, 0.25, 4)
    assert (waktu["better"], waktu["worse"]) == (2, 1)
    assert waktu["low"] <= waktu["value"] <= waktu["high"]
    # An item without a score in one of the runs counts in neither.
    assert (rows["sumber"]["n"], rows["sumber"]["before"], rows["sumber"]["value"]) == (1, 0.5, 0.5)
    assert "terkini" not in rows


def test_real_and_made_up_companies_are_also_shown_apart() -> None:
    rows = changes(build_comparison([BASE, FULL], "base", GROUPS))
    assert rows["periode"]["value"] == pytest.approx(2 / 3)
    assert rows[f"periode, {REAL}"]["value"] == 0 and rows[f"periode, {REAL}"]["n"] == 1
    assert rows[f"periode, {MADE_UP}"]["value"] == 1 and rows[f"periode, {MADE_UP}"]["n"] == 2
    # The groups are parts of `periode`: they do not count again in the macro average.
    overall = rows["overall (macro)"]
    assert overall["value"] == pytest.approx((0.25 + 2 / 3 + 0.5) / 3)
    assert overall["after"] - overall["before"] == pytest.approx(overall["value"])
    assert (overall["n"], overall["better"], overall["worse"]) == (8, 5, 1)


def test_every_system_is_compared_with_its_own_baseline() -> None:
    other = [
        run("sys-b", "base", {"waktu-0001": 1.0}),
        run("sys-b", "full", {"waktu-0001": 0.0}),
    ]
    comparison = build_comparison([BASE, FULL, *other], "base")
    assert [s["system_id"] for s in comparison["systems"]] == ["sys-a", "sys-b"]
    assert changes(comparison, 1)["waktu"]["value"] == -1


def test_failure_tags_before_and_after() -> None:
    (system,) = build_comparison([BASE, FULL], "base")["systems"]
    assert system["failure_tags"] == [
        {"category": "waktu", "tag": "utc_as_local", "items": {"base": 1, "full": 0}},
        {"category": "waktu", "tag": "wrong_time", "items": {"base": 2, "full": 1}},
    ]


CLOSED = run("sys-a", None, {"waktu-0001": 0.0})


@pytest.mark.parametrize(
    ("runs", "problem"),
    [
        ([FULL], "no run with the setup `base`"),
        ([BASE, BASE], "two runs of sys-a"),
        ([CLOSED], "needs layer runs"),
    ],
)
def test_what_cannot_be_compared(runs: list[RunData], problem: str) -> None:
    with pytest.raises(ValueError, match=problem):
        build_comparison(runs, "base")


def test_report_with_a_comparison(tmp_path: Path) -> None:
    paths = write_report([BASE, FULL], tmp_path, TODAY, compare="base", groups=GROUPS)
    text = paths[1].read_text(encoding="utf-8")
    assert "## Change from `base`" in text and "### sys-a" in text
    assert "| waktu | full | 4 | 25.0% | 50.0% | +25.0 | [" in text
    assert f"| periode, {REAL} | full | 1 | 100.0% | 100.0% | 0.0 | [0.0, 0.0] | 0 | 0 |" in text
    assert "| Category | Tag | base | full |" in text
    assert "| waktu | `wrong_time` | 2 | 1 |" in text
    assert "| sys-a | layer-full |" in text  # setups can be told apart everywhere
    assert "## Paired differences" not in text and "Failure tags (items" not in text
    summary = json.loads(paths[0].read_text(encoding="utf-8"))
    assert summary["comparison"]["systems"][0]["baseline_run"] == "sys-a-base"


def test_a_failed_comparison_leaves_no_files(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="no run"):
        write_report([FULL], tmp_path / "out", TODAY, compare="base")
    assert not (tmp_path / "out").exists()


def test_closed_and_layer_scores_for_recent_facts_are_never_subtracted() -> None:
    closed = run("sys-a", None, {"terkini-0001": 1.0, "sumber-0001": 0.0})
    layer = run("sys-a", "full", {"terkini-0001": 0.0, "sumber-0001": 1.0})
    summary = build_summary([closed, layer], TODAY)
    assert [p["category"] for p in summary["paired"]] == ["sumber"]
    assert "two scores are not comparable" in render_markdown(summary)
    both_layer = build_summary([run("sys-a", "base", {"terkini-0001": 0.0}), layer], TODAY)
    assert [p["category"] for p in both_layer["paired"]] == ["terkini"]
    assert "not comparable" not in render_markdown(build_summary([closed], TODAY))


def test_groups_of_the_real_items() -> None:
    groups = company_groups(load_items(ITEMS_DIR))
    real = sorted(i for i, name in groups.items() if name == REAL)
    assert real == [f"periode-{n:04d}" for n in range(4, 14)]
    assert sum(name == MADE_UP for name in groups.values()) == 23


def test_command_line_names_the_problem(tmp_path: Path) -> None:
    result = CliRunner().invoke(
        app,
        ["report", "--runs", "nope", "--compare", "base", "--runs-dir", str(tmp_path)]
        + ["--out", str(tmp_path / "out")],
    )
    assert result.exit_code == 1 and "nope" in result.output
