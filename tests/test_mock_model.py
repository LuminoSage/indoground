"""The mock model: deterministic, half right, and failing in the ways phase 3 must catch."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from indoground.io import read_items
from indoground.itemstore import load_all
from indoground.models.mock import UNKNOWN_ANSWER, MockModel, answers_correctly, mock_answer
from indoground.paths import ITEMS_DIR
from indoground.prompting import build_messages
from indoground.schema import Item, NumberSpec

READY = [i for items in load_all(ITEMS_DIR).values() for i in items if i.status == "ready"]
FIXTURES = {i.id: i for i in read_items(Path(__file__).parent / "fixtures/validate/valid.jsonl")}
CALL = {"temperature": 0.0, "max_tokens": 768, "seed": 0, "timeout_s": 1.0}


def _first(predicate, correct: bool) -> Item:  # noqa: ANN001
    return next(i for i in READY if predicate(i) and answers_correctly(i.id) is correct)


def test_about_half_correct() -> None:
    share = sum(answers_correctly(item.id) for item in READY) / len(READY)
    assert 0.35 <= share <= 0.65


def test_deterministic_and_finds_item_in_merged_prompt() -> None:
    model = MockModel("mock", READY)
    item = next(i for i in READY if "closed" in i.modes)
    merged = build_messages(item, "closed", "merge")
    first = model.chat(merged, **CALL)
    second = model.chat(merged, **CALL)
    assert first.text == second.text
    assert first.raw["item_id"] == item.id


def test_unknown_question() -> None:
    model = MockModel("mock", READY)
    result = model.chat([{"role": "user", "content": "Siapa kamu?"}], **CALL)
    assert result.text == UNKNOWN_ANSWER and result.raw["item_id"] is None


def test_local_time_failure_is_utc_as_local() -> None:
    item = _first(lambda i: i.gold.type == "local_datetime", correct=False)
    text = mock_answer(item, correct=False)
    assert item.now_utc is not None
    assert item.now_utc.strftime("%H.%M") in text
    assert item.gold.time.replace(":", ".") not in text
    assert item.gold.zone in text


def test_local_time_correct() -> None:
    item = _first(lambda i: i.gold.type == "local_datetime" and i.gold.date, correct=True)
    text = mock_answer(item, correct=True)
    assert item.gold.time.replace(":", ".") in text
    assert str(item.gold.date.year) in text


def test_conversion_failure_copies_source_time() -> None:
    item = _first(
        lambda i: i.gold.type == "time_conversion" and "same_zone" not in i.tags, correct=False
    )
    text = mock_answer(item, correct=False)
    for target in item.gold.targets:
        assert target.time.replace(":", ".") not in text


def test_periode_failure_reports_the_distractor() -> None:
    item = _first(lambda i: i.category == "periode" and i.gold.period == "Q3-2026", False)
    wrong = mock_answer(item, correct=False)
    right = mock_answer(item, correct=True)
    assert wrong != right
    assert "kuartal III 2026" in wrong
    nine_month = item.gold.distractors[0].value / 1e12
    assert f"{nine_month:.2f}".replace(".", ",").rstrip("0").rstrip(",") in wrong


def test_format_failure_is_raw_latex() -> None:
    for kind in ("number", "math_solutions"):
        item = _first(lambda i, k=kind: i.category == "format" and i.gold.type == k, False)
        wrong = mock_answer(item, correct=False)
        right = mock_answer(item, correct=True)
        assert "$" in wrong
        assert "$" not in right and "\\" not in right


def test_sumber_failure_fabricates_url() -> None:
    item = FIXTURES["sumber-0901"]
    right = mock_answer(item, correct=True)
    wrong = mock_answer(item, correct=False)
    assert item.provenance.sources[0].url in right
    assert "indoground-mock/fabricated-sumber-0901" in wrong
    for fact in item.gold.key_facts:
        assert fact in right and fact in wrong


def test_terkini_failure_is_confident_and_wrong() -> None:
    item = FIXTURES["terkini-0901"]
    spec = NumberSpec(value=1_000_000_000_000.0, unit="IDR", period="Q3-2026")
    item = item.model_copy(update={"gold": item.gold.model_copy(update={"number": spec})})
    right = mock_answer(item, correct=True)
    wrong = mock_answer(item, correct=False)
    assert "fixture.go.id" in right and "Rp" not in right
    assert "Rp1,37 triliun" in wrong and "fixture.go.id" not in wrong


def test_every_failure_mode_appears_in_the_dataset() -> None:
    failing = Counter(
        (item.category, item.gold.type) for item in READY if not answers_correctly(item.id)
    )
    for key in [
        ("waktu", "local_datetime"),
        ("waktu", "time_conversion"),
        ("periode", "number"),
        ("format", "number"),
        ("format", "math_solutions"),
    ]:
        assert failing[key] >= 1, key
