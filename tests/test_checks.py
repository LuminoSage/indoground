"""Golden fixtures for every check (SPEC 8): pass, fail and edge cases.

Each line of `tests/fixtures/checks/<check>.jsonl` names an item, a mode and an answer, plus the
evidence the scorer would gather (URL statuses, judge verdicts) and the expected status and
failure tags, written by hand. Answers marked `mock_correct` or `mock_wrong` are MockModel
outputs; a test below keeps them in step with the mock. The LLM extractor is off throughout.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest

from indoground.allowlist import Allowlist
from indoground.checks.registry import CHECKS
from indoground.extract import gazetteer_places, regex_extract
from indoground.io import read_items
from indoground.models.mock import mock_answer
from indoground.paths import ITEMS_DIR
from indoground.reference import Gazetteer
from indoground.runner import load_items
from indoground.schema import Evidence, Generation, Item

FIXTURES = Path(__file__).parent / "fixtures"
ALLOWLIST = Allowlist.load()
PLACES = gazetteer_places(Gazetteer.load())
ITEMS: dict[str, Item] = {i.id: i for i in load_items(ITEMS_DIR)} | {
    i.id: i for i in read_items(FIXTURES / "items_fictional.jsonl")
}
CASES = [
    json.loads(line)
    for path in sorted((FIXTURES / "checks").glob("*.jsonl"))
    for line in path.read_text(encoding="utf-8").splitlines()
    if line.strip()
]


def _case_id(case: dict[str, Any]) -> str:
    return f"{case['check']}-{case['case']}-{case['item']}-{case['mode']}"


def run_case(case: dict[str, Any]) -> Any:
    item = ITEMS[case["item"]]
    generation = Generation(
        run_id="fixture",
        system_id="mock",
        mode=case["mode"],
        item_id=item.id,
        prompt_hash="fixture",
        messages=[],
        output_text=case["output"],
        trace=case["trace"],
        created_at=dt.datetime(2026, 12, 17, tzinfo=dt.UTC),
    )
    extraction = regex_extract(item, case["output"], ALLOWLIST.publisher_map(), PLACES(item))
    evidence = Evidence(
        url_status=case["evidence"].get("url_status", {}),
        fact_verdicts=case["evidence"].get("fact_verdicts"),
        allowed_domains=list(ALLOWLIST.patterns),
    )
    extraction = extraction.model_copy(update={"evidence": evidence})
    return CHECKS[case["check"]](item, generation, extraction)


@pytest.mark.parametrize("case", CASES, ids=_case_id)
def test_golden_case(case: dict[str, Any]) -> None:
    result = run_case(case)
    assert result.name == case["check"]
    assert (result.status, result.failure_tags) == (
        case["expected"]["status"],
        case["expected"]["failure_tags"],
    ), result.detail


def test_every_check_has_pass_fail_and_edge_cases() -> None:
    kinds: dict[str, set[str]] = {}
    for case in CASES:
        kinds.setdefault(case["check"], set()).add(case["case"])
    assert set(kinds) == set(CHECKS)
    for check, seen in kinds.items():
        assert {"pass", "fail", "edge"} <= seen, check


@pytest.mark.parametrize(
    "case", [c for c in CASES if c["source"].startswith("mock_")], ids=_case_id
)
def test_mock_outputs_match_the_mock(case: dict[str, Any]) -> None:
    correct = case["source"] == "mock_correct"
    assert case["output"] == mock_answer(ITEMS[case["item"]], correct)


def test_fictional_fixture_items_are_marked_fictional() -> None:
    for item in read_items(FIXTURES / "items_fictional.jsonl"):
        assert "(fiktif)" in item.question
        assert item.provenance.method == "synthetic"
        assert "fiktif" in item.tags


def test_registry_covers_every_check_name_used_in_items() -> None:
    used = {name for item in ITEMS.values() for name in item.checks}
    assert used <= set(CHECKS)
