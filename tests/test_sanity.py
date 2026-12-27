"""Sanity prompts: selection, flags and exit codes, with the mock and a fake model."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from indoground import cli
from indoground.config import SystemConfig
from indoground.io import read_items
from indoground.models.base import ChatResult, ModelError, ServingInfo
from indoground.paths import SEED_FILE, SYSTEMS_DIR
from indoground.sanity import inspect_answer, pick_prompts, run_sanity
from indoground.schema import CATEGORIES

SEEDS = read_items(SEED_FILE)
SYSTEM = SystemConfig(system_id="s", adapter="mock", model="m", system_role="merge")
GOOD = "Sekarang pukul 17.30 WIT di Jayapura, dan itu adalah waktu setempat."
runner = CliRunner()


class FakeModel:
    system_id = "s"

    def __init__(self, reply: str | Exception = GOOD, tokens_out: int = 20) -> None:
        self.reply, self.tokens_out = reply, tokens_out
        self.requests: list[tuple[list[dict[str, Any]], dict[str, Any]]] = []

    def chat(self, messages: list[dict[str, Any]], **settings: Any) -> ChatResult:
        self.requests.append((messages, settings))
        if isinstance(self.reply, Exception):
            raise self.reply
        return ChatResult(self.reply, tokens_in=5, tokens_out=self.tokens_out, latency_ms=1200)

    def serving_info(self) -> ServingInfo:
        return ServingInfo("ollama 0.40.22", "ab" * 32)


def test_one_prompt_per_category_including_drafts() -> None:
    prompts = pick_prompts(SEEDS)
    assert [item.category for item, _ in prompts] == list(CATEGORIES)
    modes = {item.category: mode for item, mode in prompts}
    assert modes["periode"] == "context" and modes["waktu"] == "closed"
    statuses = {item.category: item.status for item, _ in prompts}
    assert statuses["sumber"] == statuses["terkini"] == "draft"


def test_retired_items_are_never_used() -> None:
    retired = [i.model_copy(update={"status": "retired"}) for i in SEEDS]
    assert pick_prompts(retired) == []


def test_prompts_use_the_real_builder_and_settings() -> None:
    model = FakeModel()
    results = list(run_sanity(SYSTEM, model, SEEDS))
    assert len(results) == 5 and not any(r.failures or r.warnings for r in results)
    for messages, settings in model.requests:
        assert [m["role"] for m in messages] == ["user"]  # merged, as for the Gemma systems
        assert (settings["temperature"], settings["seed"], settings["max_tokens"]) == (0.0, 0, 768)


@pytest.mark.parametrize(
    ("text", "tokens", "failure", "warning"),
    [
        (GOOD, 20, None, None),
        ("154 cm\u00b2", 5, None, None),  # too short to judge the language
        ("  \n", 0, "empty", None),
        ("Pukul 17.30 WIT.<end_of_turn>", 9, "template tokens", None),
        ("<|im_start|>assistant Pukul 17.30", 9, "template tokens", None),
        ("[INST] Pukul 17.30 [/INST]", 9, "template tokens", None),
        (GOOD, 768, None, "token limit"),
        ("Kamu adalah asisten AI untuk pengguna di Indonesia. Jawab", 9, None, "system prompt"),
        ("The local time there is half past five today", 10, None, "Indonesian"),
    ],
)
def test_flags(text: str, tokens: int, failure: str | None, warning: str | None) -> None:
    failures, warnings = inspect_answer(text, tokens, 768)
    assert (failure in failures[0]) if failure else failures == []
    assert (warning in warnings[0]) if warning else warnings == []


def test_model_errors_are_failures_and_the_rest_still_run() -> None:
    results = list(run_sanity(SYSTEM, FakeModel(ModelError("HTTP 500")), SEEDS))
    assert [r.failures for r in results] == [["HTTP 500"]] * 5


def _cli(monkeypatch: pytest.MonkeyPatch, model: FakeModel) -> Any:
    monkeypatch.setattr(cli, "build_model", lambda config, items: model)
    args = ["sanity", "--system", str(SYSTEMS_DIR / "mock.yaml"), "--items", str(SEED_FILE)]
    return runner.invoke(cli.app, args)


def test_cli_prints_answers_and_serving_info(monkeypatch: pytest.MonkeyPatch) -> None:
    result = _cli(monkeypatch, FakeModel())
    assert result.exit_code == 0, result.output
    assert "server: ollama 0.40.22" in result.output and "ab" * 32 in result.output
    assert result.output.count(f"A: {GOOD}") == 5
    assert "5 prompts, 0 failed, 0 with warnings" in result.output


def test_cli_exits_1_on_a_broken_template(monkeypatch: pytest.MonkeyPatch) -> None:
    result = _cli(monkeypatch, FakeModel("<start_of_turn>model"))
    assert result.exit_code == 1
    assert "FAIL: chat template tokens" in result.output and "5 failed" in result.output


def test_cli_works_with_the_mock_and_saves_no_run(tmp_path: Path) -> None:
    before = sorted(p.name for p in cli.RUNS_DIR.glob("*"))
    result = runner.invoke(cli.app, ["sanity", "--system", str(SYSTEMS_DIR / "mock.yaml")])
    assert "Sanity: 5 prompts" in result.output
    assert sorted(p.name for p in cli.RUNS_DIR.glob("*")) == before
