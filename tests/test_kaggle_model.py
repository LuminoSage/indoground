"""The Kaggle proxy adapter and `score --provider kaggle`. Nothing here touches the network."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from typer.testing import CliRunner

from indoground.cli import app
from indoground.extract import EXTRACTOR_MODEL
from indoground.judge import JUDGE_EFFORT, JUDGE_MODEL, JUDGE_SCHEMA, Judge
from indoground.llmcache import JsonlCache
from indoground.models.anthropic import AnthropicModel, SpendGuard, SpendLimitReached
from indoground.models.base import ModelError
from indoground.models.kaggle import KAGGLE_NAMES, KaggleModel
from indoground.paths import SYSTEMS_DIR

MESSAGES = [
    {"role": "system", "content": "Sistem."},
    {"role": "user", "content": "Halo?"},
]
CALL: dict[str, Any] = {"temperature": 0.0, "max_tokens": 4096, "seed": 0, "timeout_s": 30.0}
FACT = "Fakta contoh."
VERDICT = {"facts": [{"fact": FACT, "verdict": "stated", "quote": "contoh"}]}


@pytest.fixture(autouse=True)
def proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MODEL_PROXY_URL", "https://proxy.test/openapi")
    monkeypatch.setenv("MODEL_PROXY_API_KEY", "test-value")


def _body(text: str = "ok", finish_reason: str = "stop", refusal: str = "") -> dict[str, Any]:
    """The shape of a real reply, recorded from the proxy on 2026-12-28."""
    return {
        "id": "msg_1",
        "model": "anthropic/claude-sonnet-5-5@default",
        "choices": [
            {
                "finish_reason": finish_reason,
                "index": 0,
                "message": {"content": text, "refusal": refusal, "role": "assistant"},
            }
        ],
        "usage": {
            "prompt_tokens": 83,
            "completion_tokens": 175,
            "cost": {
                "input_tokens_cost_nanodollars": 166000,
                "output_tokens_cost_nanodollars": 1750000,
            },
        },
    }


def _model(*replies: httpx.Response | Exception, **options: Any) -> tuple[KaggleModel, list, list]:
    waiting, seen, sleeps = list(replies), [], []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        reply = waiting.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    client = httpx.Client(transport=httpx.MockTransport(handler))
    name = options.pop("model", JUDGE_MODEL)
    return KaggleModel("judge", name, client=client, sleep=sleeps.append, **options), seen, sleeps


def test_request_and_response() -> None:
    model, seen, _ = _model(
        httpx.Response(200, json=_body("Halo.")), effort=JUDGE_EFFORT, output_schema=JUDGE_SCHEMA
    )
    result = model.chat(MESSAGES, **CALL)
    (request,) = seen
    assert request.url == "https://proxy.test/openapi/chat/completions"
    assert request.headers["authorization"] == "Bearer test-value"
    assert json.loads(request.content) == {
        "model": KAGGLE_NAMES[JUDGE_MODEL],
        "messages": MESSAGES,
        "max_tokens": 4096,
        "reasoning_effort": "medium",
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "reply", "strict": True, "schema": JUDGE_SCHEMA},
        },
    }
    assert (result.text, result.tokens_in, result.tokens_out) == ("Halo.", 83, 175)
    assert model.cost_usd == pytest.approx(0.001916)
    assert model.guard.input_tokens == 83


@pytest.mark.parametrize("url", ["https://p.test", "https://p.test/", "https://p.test/genai"])
def test_proxy_address_forms(url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MODEL_PROXY_URL", url)
    model, seen, _ = _model(httpx.Response(200, json=_body()))
    model.chat(MESSAGES, **CALL)
    assert seen[0].url == "https://p.test/openapi/chat/completions"


def test_both_default_models_have_a_kaggle_name() -> None:
    assert {JUDGE_MODEL, EXTRACTOR_MODEL} <= set(KAGGLE_NAMES)
    assert _model(model="vendor/other")[0].kaggle_name == "vendor/other"
    with pytest.raises(ValueError, match="no Kaggle name known for other"):
        KaggleModel("judge", "other")


def test_passing_errors_are_retried() -> None:
    model, seen, sleeps = _model(
        httpx.Response(429, json={"message": "slow down"}),
        httpx.ConnectError("lost"),
        httpx.Response(200, json=_body()),
    )
    assert model.chat(MESSAGES, **CALL).text == "ok"
    assert len(seen) == 3 and sleeps == [2.0, 4.0]


@pytest.mark.parametrize(("status", "calls"), [(400, 1), (403, 1), (429, 3), (503, 3)])
def test_lasting_errors_name_the_status(status: int, calls: int) -> None:
    replies = [httpx.Response(status, json={"message": "failed"}) for _ in range(3)]
    model, seen, _ = _model(*replies)
    with pytest.raises(ModelError, match=f"HTTP {status}.*failed") as caught:
        model.chat(MESSAGES, **CALL)
    assert len(seen) == calls
    assert "test-value" not in str(caught.value)


@pytest.mark.parametrize(
    ("body", "match"),
    [
        (_body('{"facts":[', finish_reason="length"), "cut off at max_tokens"),
        (_body("", refusal="no"), "declined"),
        (_body("", finish_reason="content_filter"), "declined"),
        ({"choices": None}, "unexpected body"),
        ({"choices": [{"message": None}]}, "unexpected body"),
    ],
)
def test_unusable_replies(body: dict, match: str) -> None:
    model, _, _ = _model(httpx.Response(200, json=body), output_schema=JUDGE_SCHEMA)
    with pytest.raises(ModelError, match=match):
        model.chat(MESSAGES, **CALL)


def test_spend_guard_stops_before_the_call() -> None:
    model, seen, _ = _model(guard=SpendGuard(max_calls=0))
    with pytest.raises(SpendLimitReached):
        model.chat(MESSAGES, **CALL)
    assert seen == []


def test_outside_kaggle_there_is_no_call(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MODEL_PROXY_API_KEY")
    model, seen, _ = _model()
    with pytest.raises(ModelError, match="MODEL_PROXY_API_KEY not set"):
        model.chat(MESSAGES, **CALL)
    assert seen == []


def test_verdicts_made_on_kaggle_are_reused_on_the_laptop(tmp_path: Path) -> None:
    cache = tmp_path / "judge.jsonl"
    model, _, _ = _model(httpx.Response(200, json=_body(json.dumps(VERDICT))))
    on_kaggle = Judge(model, cache=JsonlCache(cache))
    assert on_kaggle.verdicts("Apa?", [FACT], "contoh")[0].verdict == "stated"
    # No client and no key: any call would fail.
    laptop = Judge(AnthropicModel("judge", JUDGE_MODEL), cache=JsonlCache(cache))
    assert laptop.verdicts("Apa?", [FACT], "contoh")[0].verdict == "stated"
    assert (laptop.calls, laptop.cache_hits) == (0, 1)


# --- score --provider kaggle ----------------------------------------------------------------


def _score(tmp_path: Path, *extra: str) -> Any:
    runs = str(tmp_path / "runs")
    runner = CliRunner()
    made = runner.invoke(
        app,
        ["gen", "--system", str(SYSTEMS_DIR / "mock.yaml"), "--mode", "context", "--limit", "1"]
        + ["--runs-dir", runs, "--cache-dir", str(tmp_path / "cache")],
    )
    assert made.exit_code == 0, made.output
    caches = [
        "--extract-cache", str(tmp_path / "extract.jsonl"),
        "--judge-cache", str(tmp_path / "judge.jsonl"),
        "--url-status", str(tmp_path / "url_status.jsonl"),
    ]  # fmt: skip
    return runner.invoke(
        app, ["score", "--run", "latest", "--runs-dir", runs, *caches, "--provider", *extra]
    )


def test_score_reports_the_quota_used(tmp_path: Path) -> None:
    result = _score(tmp_path, "kaggle")  # this item is decided by rules, so no call is made
    assert result.exit_code == 0, result.output
    assert "Kaggle AI quota used: $0.0000" in result.output


def test_score_outside_kaggle_says_where_it_works(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("MODEL_PROXY_URL")
    result = _score(tmp_path, "kaggle")
    assert result.exit_code == 1
    assert "MODEL_PROXY_URL not set" in result.output and "benchmarks/tasks/new" in result.output


def test_score_unknown_judge_name_fails_cleanly(tmp_path: Path) -> None:
    result = _score(tmp_path, "kaggle", "--judge-model", "other")
    assert result.exit_code == 1 and "no Kaggle name known for other" in result.output
