"""Layer mode in the runner, and the `gen` and `answer` commands (SPEC 7, 11)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest
from layer_helpers import CORPUS, chunk
from typer.testing import CliRunner

from indoground.cli import app
from indoground.config import SystemConfig
from indoground.io import read_items
from indoground.layer.config import load_layer_config
from indoground.layer.pipeline import STOP_AT_SOURCES, build_pipeline
from indoground.layer.verifier import NliError
from indoground.models.mock import MockModel
from indoground.paths import LAYERS_DIR, SEED_FILE, SYSTEMS_DIR
from indoground.runner import RunnerError, RunRequest, RunResult, run_generation
from indoground.runstore import read_generations
from indoground.schema import Generation, RunManifest

SEEDS = read_items(SEED_FILE)
READY = [i.id for i in SEEDS if i.status == "ready" and "layer" in i.modes]
MOCK = SystemConfig(system_id="mock", adapter="mock", model="mock")
MOCK_FILE = str(SYSTEMS_DIR / "mock.yaml")
SETUPS = ("base", "clock", "clock_formatter", "retrieval_verifier", "full", "full_v2")
WITH_SEARCH = ("retrieval_verifier", "full", "full_v2")
cli = CliRunner()


@pytest.fixture
def corpus_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "corpus"
    folder.mkdir()
    write_chunks(folder, CORPUS)
    return folder


def write_chunks(folder: Path, chunks: list) -> None:
    text = "".join(c.model_dump_json() + "\n" for c in chunks)
    (folder / "chunks.jsonl").write_text(text, encoding="utf-8", newline="\n")


def run(
    tmp_path: Path, corpus_dir: Path, setup: str, model: Any = None, **changes: Any
) -> RunResult:
    fields: dict[str, Any] = {
        "system": MOCK,
        "mode": "layer",
        "items_path": SEED_FILE,
        "runs_dir": tmp_path / "runs",
        "cache_dir": tmp_path / "cache",
        "layer": build_pipeline(
            load_layer_config(LAYERS_DIR / f"{setup}.yaml"), MOCK, corpus_dir=corpus_dir
        ),
    }
    request = RunRequest(**(fields | changes))
    return run_generation(request, model or MockModel("mock", SEEDS), sleep=lambda s: None)


def outputs(result: RunResult) -> dict[str, Generation]:
    return {g.item_id: g for g in read_generations(result.run_dir / "generations.jsonl")}


@pytest.mark.parametrize("setup", SETUPS)
def test_every_setup_runs_on_the_mock(tmp_path: Path, corpus_dir: Path, setup: str) -> None:
    result = run(tmp_path, corpus_dir, setup)
    assert result.run_id.endswith(f"-mock-layer-{setup}")
    generations = outputs(result)
    assert sorted(generations) == sorted(READY) and result.counts.errors == 0
    for generation in generations.values():
        assert generation.mode == "layer" and generation.output_text
        assert generation.trace is not None and generation.trace["layer"] == setup
        assert generation.trace["final_text"] == generation.output_text
    manifest = RunManifest.model_validate_json((result.run_dir / "manifest.json").read_text())
    assert manifest.layer is not None and manifest.layer["config"]["name"] == setup
    assert (manifest.layer["corpus"] is not None) == (setup in WITH_SEARCH)


def test_the_clock_setup_changes_only_time_questions(tmp_path: Path, corpus_dir: Path) -> None:
    base = outputs(run(tmp_path, corpus_dir, "base"))
    clock = outputs(run(tmp_path, corpus_dir, "clock"))
    changed = {i for i in base if base[i].messages != clock[i].messages}
    assert changed and all(i.startswith("waktu") for i in changed)


def test_runs_never_hold_the_text_of_corpus_documents(tmp_path: Path, corpus_dir: Path) -> None:
    """Results are published on GitHub; the downloaded documents may not be."""
    result = run(tmp_path, corpus_dir, "full")
    files = [p for p in tmp_path.rglob("*") if p.is_file() and corpus_dir not in p.parents]
    written = "\n".join(p.read_text("utf-8") for p in files)
    assert "inflasi-oktober#001" in written
    for passage in CORPUS:
        assert passage.text not in written
    # A document that is part of the item is public already and stays in the record.
    item = next(i for i in SEEDS if i.category == "periode" and i.id in READY)
    assert item.context_docs[0].text in str(outputs(result)[item.id].messages[0]["content"])


def test_setups_share_identical_model_calls(tmp_path: Path, corpus_dir: Path) -> None:
    first = MockModel("mock", SEEDS)
    run(tmp_path, corpus_dir, "base", first)
    assert first.calls == len(READY)
    second = MockModel("mock", SEEDS)
    counts = run(tmp_path, corpus_dir, "clock", second).counts
    # Only the time questions have a new prompt, but each setup keeps its own answers.
    assert second.calls == sum(1 for i in SEEDS if i.category == "waktu" and i.id in READY)
    assert (counts.new, counts.cached) == (len(READY), 0)
    third = MockModel("mock", SEEDS)
    again = run(tmp_path, corpus_dir, "clock", third).counts
    assert third.calls == 0 and again.cached == len(READY)
    forced = MockModel("mock", SEEDS)
    run(tmp_path, corpus_dir, "clock", forced, force=True)
    assert forced.calls == len(READY)


def test_a_layer_run_can_be_resumed_only_with_the_same_setup(
    tmp_path: Path, corpus_dir: Path
) -> None:
    run(tmp_path, corpus_dir, "full", run_id="r1", limit=2)
    resumed = run(tmp_path, corpus_dir, "full", run_id="r1")
    assert resumed.counts.resumed == 2 and len(outputs(resumed)) == len(READY)
    with pytest.raises(RunnerError, match="another layer setup"):
        run(tmp_path, corpus_dir, "clock", run_id="r1")
    write_chunks(corpus_dir, [*CORPUS, chunk("baru", "Halaman baru.")])
    with pytest.raises(RunnerError, match="corpus"):
        run(tmp_path, corpus_dir, "full", run_id="r1")


def test_layer_and_mode_go_together(tmp_path: Path, corpus_dir: Path) -> None:
    with pytest.raises(RunnerError, match="needs a layer"):
        run(tmp_path, corpus_dir, "base", layer=None)
    with pytest.raises(RunnerError, match="only layer mode"):
        run(tmp_path, corpus_dir, "base", mode="closed")


class Broken(MockModel):
    def chat(self, messages: list[dict[str, Any]], **options: Any):  # noqa: ANN201
        if "Jayapura" in str(messages):
            raise RuntimeError("server overloaded")
        return super().chat(messages, **options)


def test_a_failed_call_is_recorded_and_not_cached(tmp_path: Path, corpus_dir: Path) -> None:
    result = run(tmp_path, corpus_dir, "full", Broken("mock", SEEDS))
    failed = [g for g in outputs(result).values() if g.error]
    assert failed and result.counts.errors == len(failed)
    assert all("server overloaded" in (g.error or "") for g in failed)
    assert run(tmp_path, corpus_dir, "full").counts.new == len(failed)


def test_concurrency_gives_the_same_answers(tmp_path: Path, corpus_dir: Path) -> None:
    one = outputs(run(tmp_path / "a", corpus_dir, "full"))
    four = outputs(run(tmp_path / "b", corpus_dir, "full", concurrency=4))
    assert {i: g.output_text for i, g in one.items()} == {i: g.output_text for i, g in four.items()}


# --- Commands -------------------------------------------------------------------------------


def gen(tmp_path: Path, corpus_dir: Path, *args: str) -> tuple[int, str]:
    result = cli.invoke(
        app,
        ["gen", "--system", MOCK_FILE, "--items", str(SEED_FILE)]
        + ["--runs-dir", str(tmp_path / "runs"), "--cache-dir", str(tmp_path / "cache")]
        + ["--corpus-dir", str(corpus_dir), *args],
    )
    return result.exit_code, result.output


def test_gen_and_score_in_layer_mode(tmp_path: Path, corpus_dir: Path) -> None:
    full = str(LAYERS_DIR / "full.yaml")
    code, out = gen(tmp_path, corpus_dir, "--mode", "layer", "--layer", full)
    assert code == 0 and f"{len(READY)} new" in out, out
    runs = tmp_path / "runs"
    scored = cli.invoke(app, ["score", "--run", "latest", "--runs-dir", str(runs), "--no-llm",
                              "--items", str(SEED_FILE)])  # fmt: skip
    assert scored.exit_code == 0, scored.output
    folder = runs / (runs / "LATEST").read_text().strip()
    rows = [json.loads(line) for line in (folder / "scores.jsonl").read_text("utf-8").splitlines()]
    scores = {row["item_id"]: row for row in rows}
    # The clock tool gives the right time even where the mock fails on purpose.
    waktu = [scores[i]["score"] for i in scores if i.startswith("waktu")]
    assert waktu and set(waktu) == {1.0}


def test_gen_wants_a_layer_file_with_layer_mode_only(tmp_path: Path, corpus_dir: Path) -> None:
    code, out = gen(tmp_path, corpus_dir, "--mode", "layer")
    assert code == 2 and "--layer configs/layer/full.yaml" in out
    base = str(LAYERS_DIR / "base.yaml")
    code, out = gen(tmp_path, corpus_dir, "--mode", "closed", "--layer", base)
    assert code == 2 and "only goes with --mode layer" in out


def test_gen_needs_the_corpus(tmp_path: Path) -> None:
    full = str(LAYERS_DIR / "full.yaml")
    code, out = gen(tmp_path, tmp_path / "nowhere", "--mode", "layer", "--layer", full)
    assert code == 1 and "corpus build" in out


def test_a_real_system_needs_the_nli_packages(
    corpus_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "torch", None)
    system = SystemConfig(system_id="x", adapter="ollama", model="x", base_url="http://localhost:1")
    config = load_layer_config(LAYERS_DIR / "full.yaml")
    with pytest.raises(NliError):
        build_pipeline(config, system, corpus_dir=corpus_dir)
    layer = build_pipeline(config, system, corpus_dir=corpus_dir, numbers_only=True)
    assert layer.identity()["nli"] == "numbers-only"


def answer(corpus_dir: Path, *args: str) -> tuple[int, str]:
    command = ["answer", *args, "--system", MOCK_FILE, "--corpus-dir", str(corpus_dir)]
    result = cli.invoke(app, command)
    return result.exit_code, result.output


JAYAPURA = ("Sekarang jam berapa di Jayapura?", "--now", "2026-12-16T08:30:00Z")


def test_answer_shows_the_clock_in_the_trace(corpus_dir: Path) -> None:
    code, out = answer(corpus_dir, *JAYAPURA, "--trace")
    assert code == 0
    shown, trace = out.split("Trace")
    assert "17.30 WIT" in shown
    assert "Tool clock" in trace and "Rabu, 16 Desember 2026, 17.30 WIT" in trace
    code, out = answer(corpus_dir, *JAYAPURA)
    assert code == 0 and "Trace" not in out


def test_answer_works_without_a_corpus_and_says_so(tmp_path: Path) -> None:
    code, out = answer(tmp_path / "nowhere", *JAYAPURA)
    assert code == 0 and "17.30 WIT" in out and "no official sources" in out


def test_answer_with_sources_prints_every_step(corpus_dir: Path) -> None:
    question = "Berapa inflasi tahunan Oktober 2030 menurut Badan Contoh?"
    code, out = answer(corpus_dir, question, "--trace", "--layer", str(LAYERS_DIR / "full.yaml"))
    assert code == 0
    assert "inflasi-oktober#001 https://contoh.example/inflasi-oktober" in out
    assert "Attempt 1" in out


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (("Jam berapa?", "--now", "2026-12-16T08:30:00"), "time zone"),
        (("Jam berapa?", "--now", "besok"), "not a time"),
        (("Jam berapa?", "--channel", "sms"), "plain_text"),
    ],
)
def test_answer_refuses_bad_options(corpus_dir: Path, args: tuple[str, ...], message: str) -> None:
    code, out = answer(corpus_dir, *args)
    assert code == 2 and message in " ".join(out.replace("│", " ").split())


def test_the_stops_of_the_new_setup_have_their_own_cache(tmp_path: Path, corpus_dir: Path) -> None:
    """A reply that was cut short must not be reused where the whole one is asked for."""

    class Recorder(MockModel):
        stops: list[tuple[str, ...]] = []

        def chat(self, messages: Any, *, stop: Any = (), **settings: Any) -> Any:
            self.stops.append(tuple(stop))
            return super().chat(messages, stop=stop, **settings)

    model = Recorder("mock", SEEDS)
    run(tmp_path, corpus_dir, "full", model)
    assert set(model.stops) == {()}
    before = len(model.stops)
    run(tmp_path, corpus_dir, "full_v2", model)
    new = model.stops[before:]
    # The questions without sources send the same prompt as before and use the stored reply.
    assert new and set(new) == {STOP_AT_SOURCES}
