"""The facts judge (SPEC 9): rubric, parsing, caching and failure handling, with a fake model."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from indoground.judge import JUDGE_SCHEMA, Judge, JudgeError, judge_messages, parse_verdicts
from indoground.llmcache import JsonlCache
from indoground.models.base import ChatResult, ModelError

FIXTURES = Path(__file__).parent / "fixtures" / "judge"
FACT = "Ekonomi Provinsi Contoh (fiktif) tumbuh 4,1 persen pada 2023."
QUESTION = "Berapa pertumbuhan ekonomi Provinsi Contoh (fiktif) sepanjang 2023?"
ANSWER = "Ekonomi Provinsi Contoh (fiktif) tumbuh 4,1 persen pada 2023."


class FakeJudge:
    system_id = "judge"
    model = "fake-judge"

    def __init__(self, replies: list[str | Exception]) -> None:
        self.replies = replies
        self.calls = 0

    def chat(self, messages: list[dict[str, Any]], **kwargs: Any) -> ChatResult:
        self.calls += 1
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return ChatResult(text=reply, tokens_in=200, tokens_out=40, latency_ms=1)


def _reply(name: str) -> str:
    return (FIXTURES / f"{name}.json").read_text(encoding="utf-8")


def test_messages_carry_rubric_facts_and_answer() -> None:
    system, user = judge_messages(QUESTION, [FACT, "Fakta kedua."], ANSWER)
    assert system["role"] == "system"
    for word in ("stated", "entailed", "missing", "contradicted", "own knowledge"):
        assert word in system["content"]
    assert f"1. {FACT}\n2. Fakta kedua." in user["content"]
    assert f"<answer>\n{ANSWER}\n</answer>" in user["content"]


def test_verdicts_and_cache(tmp_path: Path) -> None:
    model = FakeJudge([_reply("one_stated")])
    judge = Judge(model, cache=JsonlCache(tmp_path / "judge.jsonl"))
    (verdict,) = judge.verdicts(QUESTION, [FACT], ANSWER)
    assert (verdict.verdict, verdict.quote) == ("stated", "tumbuh 4,1 persen pada 2023")
    again = Judge(FakeJudge([]), cache=JsonlCache(tmp_path / "judge.jsonl"))
    assert again.verdicts(QUESTION, [FACT], ANSWER)[0].verdict == "stated"
    assert (again.calls, again.cache_hits) == (0, 1)


def test_paraphrased_fact_keeps_gold_text() -> None:
    (verdict,) = parse_verdicts(
        {"facts": [{"fact": "lain", "verdict": "contradicted", "quote": "x"}]}, [FACT]
    )
    assert verdict.fact == FACT and verdict.verdict == "contradicted"


@pytest.mark.parametrize(
    "reply",
    [
        ModelError("declined"),
        "not json",
        '{"facts": []}',
        '{"facts": [{"fact": "a", "verdict": "maybe", "quote": null}]}',
    ],
)
def test_failures_raise_judge_error(reply: str | Exception) -> None:
    judge = Judge(FakeJudge([reply]))
    with pytest.raises(JudgeError):
        judge.verdicts(QUESTION, [FACT], ANSWER)
    assert judge.failures == 1


def test_judge_off_raises() -> None:
    with pytest.raises(JudgeError, match="off"):
        Judge(None).verdicts(QUESTION, [FACT], ANSWER)


def test_no_facts_needs_no_call() -> None:
    model = FakeJudge([])
    assert Judge(model).verdicts(QUESTION, [], ANSWER) == []
    assert model.calls == 0


def test_failed_reply_is_not_cached(tmp_path: Path) -> None:
    cache = JsonlCache(tmp_path / "judge.jsonl")
    with pytest.raises(JudgeError):
        Judge(FakeJudge(['{"facts": []}']), cache=cache).verdicts(QUESTION, [FACT], ANSWER)
    assert len(cache) == 0


def test_schema_lists_the_four_verdicts() -> None:
    verdict = JUDGE_SCHEMA["properties"]["facts"]["items"]["properties"]["verdict"]
    assert verdict["enum"] == ["stated", "entailed", "missing", "contradicted"]
