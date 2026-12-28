"""Write tests/fixtures/mock_expected.json: the verdict the scorer must give each mock answer.

Run after adding or changing ready items:  uv run python tests/fixtures/make_mock_expected.py

The expectations come from the mock's design (see `indoground.models.mock`), not from the scorer:
the mock answers a fixed half of items correctly (score 1), and gives the other half one known
failure per gold type. Nothing here calls a check, so the test compares the scorer against an
independent answer key.

The test scores with the judge off and no URL cache. A `facts` item needs both, so its expected
score is null whatever the mock answered. For an `abstain_or_cite` item it depends on the answer;
see `unsettled_checks`.
"""

from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

from indoground.models.mock import answers_correctly  # noqa: E402
from indoground.paths import ITEMS_DIR  # noqa: E402
from indoground.runner import load_items  # noqa: E402
from indoground.schema import (  # noqa: E402
    AbstainOrCiteGold,
    FactsGold,
    Item,
    LocalDatetimeGold,
    MathSolutionsGold,
    NumberGold,
    TimeConversionGold,
)

OUT = Path(__file__).parent / "mock_expected.json"
SOURCE_TIME = re.compile(r"\b(\d{2})[.:](\d{2}) (WIB|WITA|WIT)\b")


def _scale_slip(value: float, gold: float) -> bool:
    return any(
        math.isclose(value, gold * f, rel_tol=1e-6) for f in (1e-9, 1e-6, 1e-3, 1e3, 1e6, 1e9)
    )


def expected_failure(item: Item) -> list[str]:
    """Failure tags of the mock's deliberate wrong answer; [] when that answer is still right."""
    gold = item.gold
    if isinstance(gold, LocalDatetimeGold):
        assert item.now_utc is not None
        tags = ["wrong_time"]
        if gold.date is not None and item.now_utc.date() != gold.date:
            tags.append("wrong_date")
        return [*tags, "utc_as_local"]
    if isinstance(gold, TimeConversionGold):
        source = SOURCE_TIME.search(item.question)
        if source is None:
            return []
        copied = f"{source[1]}:{source[2]}"
        return [] if all(t.time == copied for t in gold.targets or []) else ["wrong_conversion"]
    if isinstance(gold, NumberGold) and item.category == "format":
        return ["raw_latex"]  # correct value wrapped in LaTeX
    if isinstance(gold, NumberGold):
        wrong = gold.distractors[0].value if gold.distractors else None
        if wrong is None:
            return []
        if _scale_slip(wrong, gold.value or 0.0):
            return ["unit_error"]
        return ["wrong_number", "wrong_period"]
    if isinstance(gold, MathSolutionsGold):
        return ["raw_latex"]  # correct values wrapped in LaTeX
    if isinstance(gold, AbstainOrCiteGold) and gold.number is not None:
        return ["overconfident_unknown"]  # states a wrong figure as fact, closed mode
    raise ValueError(f"{item.id}: no mock expectation for gold type {gold.type}")


def unsettled_checks(item: Item) -> list[str]:
    """Checks that cannot be settled for the mock's answer without the judge and the URL cache."""
    gold = item.gold
    if isinstance(gold, FactsGold):
        return ["facts_supported", "no_fabricated_url"]  # states facts and cites a URL
    if isinstance(gold, AbstainOrCiteGold):
        if answers_correctly(item.id):
            return ["no_fabricated_url"]  # declines and names an official website
        if gold.number is None:
            return ["abstain_ok"]  # states a figure that only the judge can check
    return []


def build() -> dict[str, Any]:
    expected: dict[str, Any] = {
        "_note": "Built by tests/fixtures/make_mock_expected.py from the mock's design.",
        "closed": {},
        "context": {},
    }
    for item in sorted(load_items(ITEMS_DIR), key=lambda i: i.id):
        if item.status != "ready":
            continue
        for mode in ("closed", "context"):
            if mode not in item.modes:
                continue
            if unsettled_checks(item):
                expected[mode][item.id] = {"score": None, "failure_tags": []}
                continue
            tags = [] if answers_correctly(item.id) else expected_failure(item)
            expected[mode][item.id] = {"score": 0.0 if tags else 1.0, "failure_tags": tags}
    return expected


if __name__ == "__main__":
    data = build()
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {OUT}: {len(data['closed'])} closed, {len(data['context'])} context")
