"""Runner: selection, caching, resume, retries, manifest and LATEST (SPEC 7)."""

from __future__ import annotations

import json
import platform
from pathlib import Path
from typing import Any

import pytest

from indoground.config import SystemConfig
from indoground.io import read_items
from indoground.models.base import ChatResult, ModelError, ServingInfo
from indoground.models.mock import MockModel
from indoground.paths import SEED_FILE
from indoground.runner import RunnerError, RunRequest, run_generation, select_items
from indoground.runstore import GenerationCache, read_generations, resolve_run_id
from indoground.schema import RunManifest

SEEDS = read_items(SEED_FILE)
MOCK = SystemConfig(system_id="mock", adapter="mock", model="mock")
CLOSED_IDS = [i.id for i in SEEDS if i.status == "ready" and "closed" in i.modes]


def _request(tmp_path: Path, **changes: Any) -> RunRequest:
    fields: dict[str, Any] = {
        "system": MOCK,
        "mode": "closed",
        "items_path": SEED_FILE,
        "runs_dir": tmp_path / "runs",
        "cache_dir": tmp_path / "cache",
    }
    return RunRequest(**(fields | changes))


def _run(tmp_path: Path, model: Any, **changes: Any):  # noqa: ANN202
    return run_generation(_request(tmp_path, **changes), model, sleep=lambda s: None)


class CountingMock(MockModel):
    def __init__(self) -> None:
        super().__init__("mock", SEEDS)


class FailingModel:
    """Fails the first `failures` calls for every item, then answers like the mock."""

    def __init__(self, failures: int) -> None:
        self.system_id = "mock"
        self.inner = MockModel("mock", SEEDS)
        self.failures = failures
        self.seen: dict[str, int] = {}

    def chat(self, messages: list[dict], **kwargs: Any) -> ChatResult:
        key = messages[-1]["content"]
        self.seen[key] = self.seen.get(key, 0) + 1
        if self.seen[key] <= self.failures:
            raise RuntimeError("server overloaded")
        return self.inner.chat(messages, **kwargs)


class CrashAfter(MockModel):
    """Simulates the process dying (not a normal error) after `n` calls."""

    def __init__(self, n: int) -> None:
        super().__init__("mock", SEEDS)
        self.n = n

    def chat(self, messages: list[dict], **kwargs: Any) -> ChatResult:
        if self.calls >= self.n:
            raise KeyboardInterrupt
        return super().chat(messages, **kwargs)


def test_select_a_few_items_of_each_category() -> None:
    chosen = select_items(SEEDS, "layer", per_category=1)
    categories = [item.category for item in chosen]
    ready = {i.category for i in SEEDS if i.status == "ready" and "layer" in i.modes}
    assert len(categories) == len(set(categories)) and set(categories) == ready
    assert [i.id for i in chosen] == sorted(i.id for i in chosen)


def test_select_items() -> None:
    assert [i.id for i in select_items(SEEDS, "closed")] == sorted(CLOSED_IDS)
    assert [i.id for i in select_items(SEEDS, "context")] == [
        "periode-0001",
        "periode-0002",
        "periode-0003",
    ]
    assert [i.id for i in select_items(SEEDS, "closed", category="waktu", limit=2)] == [
        "waktu-0001",
        "waktu-0002",
    ]
    assert all(i.status == "ready" for i in select_items(SEEDS, "closed"))


def test_cache_miss_then_hit(tmp_path: Path) -> None:
    model = CountingMock()
    first = _run(tmp_path, model)
    assert (first.counts.new, first.counts.cached) == (len(CLOSED_IDS), 0)
    second = _run(tmp_path, model)
    assert (second.counts.new, second.counts.cached) == (0, len(CLOSED_IDS))
    assert model.calls == len(CLOSED_IDS)
    assert first.run_id != second.run_id
    copied = read_generations(second.run_dir / "generations.jsonl")
    assert {g.run_id for g in copied} == {second.run_id}
    assert len(GenerationCache(tmp_path / "cache", "mock")) == len(CLOSED_IDS)


def test_force_calls_the_model_again(tmp_path: Path) -> None:
    model = CountingMock()
    _run(tmp_path, model)
    forced = _run(tmp_path, model, force=True)
    assert forced.counts.new == len(CLOSED_IDS)
    assert model.calls == 2 * len(CLOSED_IDS)


def test_resume_after_crash(tmp_path: Path) -> None:
    with pytest.raises(KeyboardInterrupt):
        _run(tmp_path, CrashAfter(3), run_id="crashed")
    partial = read_generations(tmp_path / "runs" / "crashed" / "generations.jsonl")
    assert len(partial) == 3

    model = CountingMock()
    resumed = _run(tmp_path, model, run_id="crashed")
    assert resumed.counts.resumed == 3
    assert resumed.counts.new + resumed.counts.cached == len(CLOSED_IDS) - 3
    assert model.calls == len(CLOSED_IDS) - 3
    final = read_generations(resumed.run_dir / "generations.jsonl")
    assert [g.item_id for g in final] == sorted(CLOSED_IDS)


def test_retries_then_success(tmp_path: Path) -> None:
    sleeps: list[float] = []
    result = run_generation(_request(tmp_path), FailingModel(2), sleep=sleeps.append)
    assert result.counts.errors == 0 and result.counts.new == len(CLOSED_IDS)
    assert sleeps[:2] == [1.0, 2.0]


def test_errors_are_recorded_not_cached_and_retried_on_resume(tmp_path: Path) -> None:
    broken = _run(tmp_path, FailingModel(99), run_id="flaky")
    assert broken.counts.errors == len(CLOSED_IDS)
    assert all("failed after 3 attempts" in line for line in broken.errors)
    generations = read_generations(broken.run_dir / "generations.jsonl")
    assert all(g.error and g.output_text is None for g in generations)
    assert len(GenerationCache(tmp_path / "cache", "mock")) == 0

    fixed = _run(tmp_path, CountingMock(), run_id="flaky")
    assert fixed.counts.new == len(CLOSED_IDS) and fixed.counts.errors == 0
    final = read_generations(fixed.run_dir / "generations.jsonl")
    assert len(final) == len(CLOSED_IDS) and all(g.error is None for g in final)


def test_manifest_and_latest(tmp_path: Path) -> None:
    result = _run(tmp_path, CountingMock(), limit=2)
    data = json.loads((result.run_dir / "manifest.json").read_text(encoding="utf-8"))
    manifest = RunManifest.model_validate(data)
    assert manifest.run_id == result.run_id
    assert manifest.system["system_id"] == "mock"
    assert (manifest.temperature, manifest.seed, manifest.max_tokens) == (0.0, 0, 768)
    assert manifest.context_tokens == 8192
    assert manifest.items_file_hashes and all(
        len(h) == 64 for h in manifest.items_file_hashes.values()
    )
    assert manifest.filters == {
        "category": None,
        "limit": 2,
        "per_category": None,
        "force": False,
    }
    assert manifest.counts.selected == 2 and manifest.counts.new == 2
    assert manifest.finished_at is not None and manifest.finished_at >= manifest.started_at
    node = platform.node()
    assert manifest.host and (not node or node not in manifest.host)
    assert resolve_run_id(tmp_path / "runs", "latest") == result.run_id
    log = (result.run_dir / "log.txt").read_text(encoding="utf-8").splitlines()
    assert len(log) == 2 and all(" new " in line for line in log)


def test_concurrency_gives_the_same_outputs(tmp_path: Path) -> None:
    one = _run(tmp_path / "a", CountingMock())
    four = _run(tmp_path / "b", CountingMock(), concurrency=4)
    texts = [
        {g.item_id: g.output_text for g in read_generations(r.run_dir / "generations.jsonl")}
        for r in (one, four)
    ]
    assert texts[0] == texts[1]


def test_unknown_mode(tmp_path: Path) -> None:
    with pytest.raises(RunnerError, match="unknown mode"):
        _run(tmp_path, CountingMock(), mode="chatty")


def test_cannot_resume_a_run_of_another_system(tmp_path: Path) -> None:
    _run(tmp_path, CountingMock(), run_id="r1", limit=1)
    other = MOCK.model_copy(update={"system_id": "other"})
    with pytest.raises(RunnerError, match="cannot resume"):
        _run(tmp_path, CountingMock(), run_id="r1", system=other)


# --- What is being served -------------------------------------------------------------------

SHA_A, SHA_B = "a" * 64, "b" * 64


class ServedModel(CountingMock):
    """A model whose server can say which file it serves, as Ollama does."""

    def __init__(self, sha256: str | None = SHA_A, error: str | None = None) -> None:
        super().__init__()
        self.sha256, self.error = sha256, error

    def serving_info(self) -> ServingInfo:
        if self.error:
            raise ModelError(self.error)
        return ServingInfo("ollama 0.40.22", self.sha256)


def _manifest(result: Any) -> RunManifest:
    return RunManifest.model_validate_json(
        (result.run_dir / "manifest.json").read_text(encoding="utf-8")
    )


@pytest.mark.parametrize("pinned", [None, SHA_A])
def test_manifest_records_what_the_server_serves(tmp_path: Path, pinned: str | None) -> None:
    system = MOCK.model_copy(update={"model_file_sha256": pinned})
    manifest = _manifest(_run(tmp_path, ServedModel(), system=system, limit=1))
    assert (manifest.model_sha256, manifest.server_version) == (SHA_A, "ollama 0.40.22")


def test_manifest_falls_back_to_the_config_hash(tmp_path: Path) -> None:
    system = MOCK.model_copy(update={"model_file_sha256": SHA_B})
    manifest = _manifest(_run(tmp_path, CountingMock(), system=system, limit=1))
    assert (manifest.model_sha256, manifest.server_version) == (SHA_B, None)


def test_wrong_model_file_stops_before_any_call(tmp_path: Path) -> None:
    system = MOCK.model_copy(update={"model_file_sha256": SHA_B})
    model = ServedModel()
    with pytest.raises(RunnerError, match="pins model file sha256"):
        _run(tmp_path, model, system=system)
    assert model.calls == 0
    assert not (tmp_path / "runs").exists()


def test_unreachable_server_stops_before_any_call(tmp_path: Path) -> None:
    with pytest.raises(RunnerError, match="cannot reach"):
        _run(tmp_path, ServedModel(error="cannot reach Ollama at http://x"))
    assert not (tmp_path / "runs").exists()


def test_cannot_resume_with_another_model_file(tmp_path: Path) -> None:
    _run(tmp_path, ServedModel(SHA_A), run_id="r1", limit=1)
    with pytest.raises(RunnerError, match="Start a new run"):
        _run(tmp_path, ServedModel(SHA_B), run_id="r1")


@pytest.mark.parametrize("key", ["done_reason", "finish_reason"])
def test_why_an_answer_ended_is_recorded(tmp_path: Path, key: str) -> None:
    class Stuck(MockModel):
        def chat(self, messages: list[dict], **kwargs: Any) -> ChatResult:
            return ChatResult("ya ya", None, None, 1, raw={key: "repeat_limit"})

    result = _run(tmp_path, Stuck("mock", SEEDS))
    generations = read_generations(result.run_dir / "generations.jsonl")
    assert result.counts.errors == 0  # a stuck answer is an answer, and is scored
    assert {g.finish_reason for g in generations} == {"repeat_limit"}
