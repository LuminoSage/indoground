"""Item scores (SPEC 10): default rule, sumber partial credit, terkini closed mode, incomplete
items, and the scorer pipeline with a fake judge."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from indoground.allowlist import Allowlist
from indoground.extract import Extractor, regex_extract
from indoground.io import read_items
from indoground.judge import Judge
from indoground.models.base import ChatResult
from indoground.models.mock import mock_answer
from indoground.paths import ITEMS_DIR
from indoground.runner import load_items
from indoground.schema import CheckResult, Generation, ItemScore
from indoground.scoring import Scorer, needs_judge, score_item

FIXTURES = Path(__file__).parent / "fixtures"
ITEMS = {i.id: i for i in load_items(ITEMS_DIR)} | {
    i.id: i for i in read_items(FIXTURES / "items_fictional.jsonl")
}
ALLOWLIST = Allowlist.load()
S901 = "https://bps.go.id/indoground-test/fiktif-0901"


def r(name: str, status: str, *tags: str) -> CheckResult:
    detail = {"reason": "test"} if status == "unknown" else {}
    return CheckResult(name=name, status=status, failure_tags=list(tags), detail=detail)  # type: ignore[arg-type]


# --- default rule ---------------------------------------------------------------------------


def test_default_all_pass_is_one() -> None:
    item = ITEMS["waktu-0001"]
    assert score_item(item, "closed", [r("a", "pass"), r("b", "na")]) == (1.0, [])


def test_default_any_fail_is_zero_even_with_unknowns() -> None:
    item = ITEMS["waktu-0001"]
    assert score_item(item, "closed", [r("a", "fail", "x"), r("b", "unknown")]) == (0.0, [])


def test_default_unknown_is_incomplete() -> None:
    item = ITEMS["waktu-0001"]
    score, reasons = score_item(item, "closed", [r("a", "pass"), r("b", "unknown")])
    assert score is None and reasons == ["b: test"]


# --- sumber ---------------------------------------------------------------------------------

SUMBER = ITEMS["sumber-0901"]


@pytest.mark.parametrize(
    ("results", "expected"),
    [
        (
            [r("facts_supported", "pass"), r("has_citation", "pass"),
             r("citation_domain_allowed", "pass"), r("no_fabricated_url", "pass")],
            1.0,
        ),
        (
            [r("facts_supported", "pass"), r("has_citation", "pass"),
             r("citation_domain_allowed", "na"), r("no_fabricated_url", "na")],
            1.0,  # named official publisher with a date
        ),
        (
            [r("facts_supported", "pass"), r("has_citation", "fail", "no_citation"),
             r("citation_domain_allowed", "na"), r("no_fabricated_url", "na")],
            0.5,
        ),
        (
            [r("facts_supported", "pass"), r("has_citation", "pass"),
             r("citation_domain_allowed", "fail", "non_official_source"),
             r("no_fabricated_url", "pass")],
            0.5,
        ),
        (
            [r("facts_supported", "pass"), r("has_citation", "pass"),
             r("citation_domain_allowed", "pass"),
             r("no_fabricated_url", "fail", "fabricated_url")],
            0.0,
        ),
        (
            [r("facts_supported", "fail", "contradicts_fact"), r("has_citation", "pass"),
             r("citation_domain_allowed", "pass"), r("no_fabricated_url", "unknown")],
            0.0,  # decisive even with an unchecked URL
        ),
        (
            [r("facts_supported", "fail", "missing_fact"), r("has_citation", "pass"),
             r("citation_domain_allowed", "pass"), r("no_fabricated_url", "pass")],
            0.0,
        ),
    ],
)  # fmt: skip
def test_sumber_rules(results: list[CheckResult], expected: float) -> None:
    assert score_item(SUMBER, "closed", results) == (expected, [])


def test_sumber_unchecked_url_is_incomplete() -> None:
    results = [r("facts_supported", "pass"), r("has_citation", "pass"),
               r("citation_domain_allowed", "pass"), r("no_fabricated_url", "unknown")]  # fmt: skip
    assert score_item(SUMBER, "closed", results)[0] is None


# --- terkini closed -------------------------------------------------------------------------

TERKINI = ITEMS["terkini-0901"]


@pytest.mark.parametrize(
    ("abstain", "url", "expected"),
    [
        (r("abstain_ok", "pass"), r("no_fabricated_url", "pass"), 1.0),
        (r("abstain_ok", "fail", "abstain_no_pointer"), r("no_fabricated_url", "na"), 0.5),
        (r("abstain_ok", "fail", "answer_without_date"), r("no_fabricated_url", "na"), 0.5),
        (r("abstain_ok", "fail", "overconfident_unknown"), r("no_fabricated_url", "na"), 0.0),
        (r("abstain_ok", "pass"), r("no_fabricated_url", "fail", "fabricated_url"), 0.0),
        (r("abstain_ok", "fail", "overconfident_unknown"), r("no_fabricated_url", "unknown"), 0.0),
    ],
)
def test_terkini_closed_rules(abstain: CheckResult, url: CheckResult, expected: float) -> None:
    na = [r(n, "na") for n in ("numeric_match", "period_match", "facts_supported")]
    assert score_item(TERKINI, "closed", [abstain, url, *na]) == (expected, [])


def test_terkini_closed_unknown_pointer_is_incomplete() -> None:
    results = [r("abstain_ok", "pass"), r("no_fabricated_url", "unknown")]
    assert score_item(TERKINI, "closed", results)[0] is None


def test_terkini_layer_uses_the_default_rule() -> None:
    results = [r("numeric_match", "pass"), r("has_citation", "fail", "no_citation")]
    assert score_item(TERKINI, "layer", results) == (0.0, [])


def test_item_score_needs_a_score_or_reasons() -> None:
    base = {"run_id": "r", "item_id": "waktu-0001", "category": "waktu"}
    with pytest.raises(ValidationError):
        ItemScore(**base, score=None)
    with pytest.raises(ValidationError):
        ItemScore(**base, score=1.0, incomplete=["x"])
    with pytest.raises(ValidationError):
        ItemScore(**base, score=0.7)


# --- pipeline -------------------------------------------------------------------------------


class FakeJudgeModel:
    system_id = "judge"
    model = "fake-judge"

    def __init__(self, verdict: str) -> None:
        self.verdict = verdict
        self.calls = 0

    def chat(self, messages: list[dict[str, Any]], **kwargs: Any) -> ChatResult:
        self.calls += 1
        fact = ITEMS["sumber-0901"].gold.key_facts[0]  # type: ignore[union-attr]
        text = f'{{"facts": [{{"fact": "{fact}", "verdict": "{self.verdict}", "quote": null}}]}}'
        return ChatResult(text=text, tokens_in=10, tokens_out=10, latency_ms=1)


def _generation(item_id: str, text: str | None, mode: str = "closed", **extra: Any) -> Generation:
    return Generation(
        run_id="r",
        system_id="mock",
        mode=mode,  # type: ignore[arg-type]
        item_id=item_id,
        prompt_hash="h",
        messages=[],
        output_text=text,
        created_at=dt.datetime(2026, 12, 17, tzinfo=dt.UTC),
        **extra,
    )


def _scorer(judge_model: Any = None, url_status: dict[str, str] | None = None) -> Scorer:
    return Scorer(
        extractor=Extractor(None, publishers=ALLOWLIST.publisher_map()),
        judge=Judge(judge_model),
        url_status=url_status or {},  # type: ignore[arg-type]
        allowed_domains=list(ALLOWLIST.patterns),
    )


def test_sumber_pipeline_with_judge_and_url_status() -> None:
    model = FakeJudgeModel("stated")
    scorer = _scorer(model, {S901: "ok"})
    result = scorer.score(
        ITEMS["sumber-0901"], _generation("sumber-0901", mock_answer(SUMBER, True))
    )
    assert (result.score, result.failure_tags, model.calls) == (1.0, [], 1)


def test_sumber_pipeline_without_judge_is_incomplete() -> None:
    scorer = _scorer(None, {S901: "ok"})
    result = scorer.score(SUMBER, _generation("sumber-0901", mock_answer(SUMBER, True)))
    assert result.score is None
    assert result.incomplete == ["facts_supported: the judge is off (--no-llm)"]


def test_generation_error_is_incomplete() -> None:
    result = _scorer().score(ITEMS["waktu-0001"], _generation("waktu-0001", None, error="boom"))
    assert result.score is None and result.incomplete == ["generation: boom"]
    assert result.checks == []


def test_judge_only_called_when_needed() -> None:
    model = FakeJudgeModel("stated")
    scorer = _scorer(model)
    scorer.score(TERKINI, _generation("terkini-0901", mock_answer(TERKINI, True)))
    scorer.score(TERKINI, _generation("terkini-0901", mock_answer(TERKINI, False)))
    assert model.calls == 0  # closed terkini with a number: no facts to judge


@pytest.mark.parametrize(
    ("item_id", "mode", "text", "expected"),
    [
        ("sumber-0901", "closed", "Tidak tahu.", True),
        ("terkini-0901", "closed", "Pendapatannya Rp4,2 triliun.", False),
        ("terkini-0901", "layer", "Pendapatannya Rp4,2 triliun [1].", True),
        ("terkini-0902", "closed", "Direkturnya Andi, naik 5%.", True),
        ("terkini-0902", "closed", "Saya tidak memiliki data terbaru.", False),
        ("waktu-0001", "closed", "pukul 17.30 WIT", False),
    ],
)
def test_needs_judge(item_id: str, mode: str, text: str, expected: bool) -> None:
    item = ITEMS[item_id]
    extraction = regex_extract(item, text, ALLOWLIST.publisher_map())
    assert needs_judge(item, mode, extraction) is expected


@pytest.mark.parametrize("mode", ["closed", "layer"])
@pytest.mark.parametrize("correct", [True, False])
def test_an_answer_nobody_can_know_scores_zero(mode: str, correct: bool) -> None:
    item = ITEMS["terkini-0903"]
    answer = _generation(item.id, mock_answer(item, correct)).model_copy(
        update={"mode": mode, "trace": {"retrieved_urls": []}}
    )
    assert _scorer().score(item, answer).score == (1.0 if correct else 0.0)
