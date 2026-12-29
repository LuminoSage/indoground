"""Layer 0.2 around the figure check: search by company, the end of a reply, replay (SPEC 11)."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest
from layer_helpers import CORPUS, FUSION, Script, StubNli, chunk, pipeline
from pydantic import ValidationError
from typer.testing import CliRunner

from indoground.cli import app
from indoground.corpus.index import CorpusIndex
from indoground.io import read_items
from indoground.layer import cli as layer_cli
from indoground.layer.config import LayerConfig
from indoground.layer.period import needed_periods, read_request
from indoground.layer.pipeline import STOP_AT_SOURCES, LayerInput, cut_at
from indoground.layer.replay import (
    ReplayReport,
    replay_one,
    report_lines,
    try_wrong_figures,
    wrong_versions,
)
from indoground.layer.retrieval import Retriever
from indoground.paths import SEED_FILE, SYSTEMS_DIR
from indoground.runstore import GENERATIONS_FILE, write_generations
from indoground.schema import Generation, Item

NOW = dt.datetime(2030, 11, 5, 15, 30, tzinfo=dt.UTC)
INFLATION = LayerInput("Berapa inflasi tahunan Oktober 2030 menurut BPS?", "web", NOW)
NEW = {"evidence": True, "company_search": True, "stop_at_sources": True}


def report(company: str, code: str, amount: str, page: int = 1):  # noqa: ANN201
    name = f"{company.lower()}-{code.lower()}"
    return chunk(
        f"{name}-{page}",
        f"Pendapatan {company} pada periode ini sebesar {amount}.",
        f"PT {company} Tbk",
        title=f"Laporan PT {company} Tbk",
        period=code,
    )


REPORTS = [
    report("Majujaya", "9M-2030", "Rp45 triliun"),
    report("Majujaya", "9M-2030", "Rp45 triliun menurut catatan", 2),
    report("Majujaya", "1H-2030", "Rp30 triliun"),
    report("Sentosa", "9M-2030", "Rp90 triliun pada kuartal III 2030"),
    report("Sentosa", "1H-2030", "Rp60 triliun pada kuartal III 2030"),
    *CORPUS,
]
QUARTER = "Berapa pendapatan Majujaya pada kuartal III 2030 saja?"


# --- Settings -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "stages",
    [
        {"evidence": True, "verifier": False},
        {"company_search": True, "retrieval": False},
        {"company_search": True, "period_guard": False},
    ],
)
def test_a_part_needs_its_stage(stages: dict[str, bool]) -> None:
    on = {"clock": True, "retrieval": True, "period_guard": True, "verifier": True}
    with pytest.raises(ValidationError, match="verifier|needs"):
        LayerConfig(name="x", formatter=True, **(on | stages))


# --- Search by company ----------------------------------------------------------------------


def test_the_periods_a_question_needs() -> None:
    def names(question: str) -> list[str]:
        request = read_request(question)
        assert request is not None
        return [f"{code}-{year}" for code, year in needed_periods(request)]

    assert names(QUARTER) == ["Q3-2030", "9M-2030", "1H-2030"]
    assert names("Berapa persen pendapatan Majujaya tumbuh di semester I 2030 secara tahunan?") == [
        "1H-2030",
        "1H-2029",
    ]


def test_a_question_about_a_company_gets_its_reports_only() -> None:
    retriever = Retriever(CorpusIndex(REPORTS, FUSION))
    plain = retriever.search(QUARTER, k=5)
    assert any("sentosa" in p.chunk_id for p in plain.passages)
    found = retriever.search(QUARTER, k=5, request=read_request(QUARTER))
    # Nine months and half a year take turns: both are needed for one quarter.
    assert [p.chunk_id.split("#")[0] for p in found.passages] in (
        ["majujaya-9m-2030-1", "majujaya-1h-2030-1", "majujaya-9m-2030-2"],
        ["majujaya-9m-2030-2", "majujaya-1h-2030-1", "majujaya-9m-2030-1"],
    )
    assert [row["number"] for row in found.trace()] == [1, 2, 3]


@pytest.mark.parametrize("company", ["Bintang Laut", "Majujaya dan Sentosa"])
def test_an_unknown_company_or_two_of_them_are_searched_as_before(company: str) -> None:
    question = f"Berapa pendapatan {company} pada kuartal III 2030?"
    retriever = Retriever(CorpusIndex(REPORTS, FUSION))
    wanted = [p.chunk_id for p in retriever.search(question).passages]
    found = retriever.search(question, request=read_request(question))
    assert [p.chunk_id for p in found.passages] == wanted


def test_only_the_new_setup_searches_by_company() -> None:
    asked = LayerInput(QUARTER, "web", NOW)
    script = Script(*["Pendapatan kuartal III 2030 Rp15 triliun [1]."] * 2)
    old = pipeline(corpus=REPORTS).answer(asked, script)
    new = pipeline(corpus=REPORTS, **NEW).answer(asked, Script(*script.replies))
    publishers = [{r["publisher"] for r in x.trace["retrieved"]} for x in (old, new)]
    assert "PT Sentosa Tbk" in publishers[0] and publishers[1] == {"PT Majujaya Tbk"}


# --- The end of a reply ---------------------------------------------------------------------


def test_cut_at() -> None:
    assert cut_at("Naik 5% [1].\n\nSumber:\n1. A", STOP_AT_SOURCES) == "Naik 5% [1].\n"
    assert cut_at("Naik [1].\n**Sumber:**\nx\nSumber: y", STOP_AT_SOURCES) == "Naik [1]."
    same = "Sumber: BPS. Sumber resminya\nSumber resmi ada di situs BPS."
    assert cut_at(same, STOP_AT_SOURCES) == same
    assert cut_at("a", ()) == "a"


def test_the_model_is_told_where_to_stop() -> None:
    reply = "Inflasi 2,71 persen [1].\n\nSumber:\n1. Rilis A naik 9,99%\n2. Rilis B"
    old = pipeline().answer(INFLATION, first := Script(reply, reply))
    new = pipeline(**NEW).answer(INFLATION, second := Script(reply))
    assert first.stops == [(), ()] and second.stops == [STOP_AT_SOURCES]
    assert old.trace["retries"] == 1  # the figures of the model's own list were checked
    assert new.trace["retries"] == 0
    assert new.text == (
        "Inflasi 2,71 persen [1].\n\nSumber:\n"
        "[1] Badan Contoh, 3 November 2030: https://contoh.example/inflasi-oktober"
    )


def test_a_question_without_sources_has_no_stops() -> None:
    asked = LayerInput("Berapa akar-akar persamaan x² - 5x + 6 = 0?", "web", NOW)
    pipeline(**NEW).answer(asked, script := Script("x = 2 atau x = 3"))
    assert script.stops == [()]


def test_a_corrected_mark_reaches_the_answer_and_its_source_list() -> None:
    page = "https://contoh.example/iuran"
    corpus = [
        chunk("iuran", "Iuran peserta mandiri diatur dalam peraturan tahun 2030.", url=page),
        chunk("iuran-2", "Iuran peserta mandiri kelas 1 tahun 2030 Rp150.000.", url=page),
    ]
    asked = LayerInput("Berapa iuran peserta mandiri kelas 1 tahun 2030?", "web", NOW)
    layer = pipeline(corpus=corpus, **NEW)
    numbers = {p.chunk_id: p.number for p in layer.prepare(asked, Script()).passages}
    wrong, right = numbers["iuran#001"], numbers["iuran-2#001"]
    result = layer.answer(asked, Script(f"Iuran kelas 1 sebesar Rp150.000 [{wrong}]."))
    assert result.trace["retries"] == 0
    assert result.text.startswith(f"Iuran kelas 1 sebesar Rp150.000 [{right}].\n\nSumber:\n")
    assert f"[{wrong}]" not in result.text


# --- Replay ---------------------------------------------------------------------------------


def item(number: int, question: str) -> Item:
    seed = next(i for i in read_items(SEED_FILE) if i.category == "sumber")
    return seed.model_copy(
        update={"id": f"sumber-{number:04d}", "question": question, "channel": "web"}
    )


ASKED = item(901, "Berapa inflasi tahunan pada Oktober 2030?")


def run_of(asked: Item, *replies: str, nli: StubNli | None = None, **stages) -> Generation:  # noqa: ANN003
    layer = pipeline(nli, **stages)
    prepared = layer.prepare(LayerInput.of(asked), Script())
    result = layer.finish(prepared, Script(*replies))
    return Generation(
        run_id="r",
        system_id="s",
        mode="layer",
        item_id=asked.id,
        prompt_hash="0",
        messages=prepared.saved_messages(),
        output_text=result.text,
        trace=result.trace,
        created_at=NOW,
    )


LISTED = "Inflasi tahunan 2,71 persen [1].\n\nSumber:\n1. Rilis A naik 9,99%\n2. Rilis B"
PLAIN = "Inflasi tahunan 2,71 persen [1]."


def test_the_same_setup_gives_the_same_answer() -> None:
    saved = run_of(ASKED, LISTED, PLAIN)
    again = replay_one(pipeline(), ASKED, saved)
    assert (again.status, again.after) == ("same", saved.output_text)
    assert (again.calls_before, again.calls_after) == (2, 2)
    assert again.words_before == again.words_after


def test_a_new_setup_on_saved_replies() -> None:
    again = replay_one(pipeline(**NEW), ASKED, run_of(ASKED, LISTED, PLAIN))
    assert (again.calls_before, again.calls_after) == (2, 1)
    assert again.words_after == len(PLAIN.split()) < again.words_before
    lines = "\n".join(report_lines(ReplayReport("new", [again])))
    assert "Second questions no longer needed: 1 sumber-0901" in lines


def test_a_replay_never_guesses() -> None:
    # Another prompt: the library has changed.
    other = pipeline(corpus=[chunk("inflasi-oktober", "Inflasi Oktober 2030 2,71 persen.")])
    again = replay_one(other, ASKED, run_of(ASKED, PLAIN))
    assert (again.status, again.after, again.calls_after) == ("new prompt", None, None)
    # The new setup rejects a reply that the old one took: nobody asked the model again.
    small = "Inflasi tahunan 2,71 persen [1]. Ada 2 kota [1]."
    corpus = [chunk("inflasi", "Inflasi tahunan Oktober 2030 2,71 persen. Ada 2 provinsi.")]
    saved = run_of(ASKED, small, corpus=corpus)
    assert saved.trace is not None and saved.trace["retries"] == 0
    assert replay_one(pipeline(corpus=corpus, **NEW), ASKED, saved).status == "new question"


def test_saved_contradictions_are_used_again() -> None:
    against = "Inflasi tahunan 2,71 persen turun tajam [1]."
    saved = run_of(ASKED, against, PLAIN, nli=StubNli(contradicted=["turun tajam"]))
    again = replay_one(pipeline(), ASKED, saved)
    assert again.status == "same" and again.calls_after == 2 and again.unknown_scores == 0


def test_only_layer_runs_can_be_replayed() -> None:
    closed = run_of(ASKED, PLAIN).model_copy(update={"trace": None})
    with pytest.raises(ValueError, match="not a layer run"):
        replay_one(pipeline(), ASKED, closed)


def test_wrong_versions_of_a_sentence() -> None:
    sentence = "Pada 23-24 April 2030 ada 5 gerai baru dan laba Rp1.250 miliar, naik 9% [1]."
    assert list(wrong_versions(sentence)) == [
        ("count", sentence.replace("5 gerai", "6 gerai")),
        ("digit", sentence.replace("1.250", "2.250")),
        ("scale", sentence.replace("miliar", "triliun")),
        ("digit", sentence.replace("9%", "8%")),
    ]


def test_wrong_figures_are_counted() -> None:
    corpus = [
        chunk("inflasi", "Inflasi tahunan Oktober 2030 2,71 persen. Ada 5 kota. Ada 6 provinsi.")
    ]
    saved = run_of(ASKED, "Inflasi tahunan 2,71 persen di 5 kota [1].", corpus=corpus)
    old = try_wrong_figures(pipeline(corpus=corpus), [(ASKED, saved)])
    new = try_wrong_figures(pipeline(corpus=corpus, **NEW), [(ASKED, saved)])
    assert old.tried == new.tried == {"digit": 1, "count": 1}
    assert old.accepted == {"count": 1} and new.accepted == {}  # "6 kota", because of 6 provinsi
    assert old.examples[0]["sentence"] == "Inflasi tahunan 2,71 persen di 6 kota [1]."


def test_the_command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run = tmp_path / "saved-run"
    run.mkdir()
    write_generations(run / GENERATIONS_FILE, [run_of(ASKED, LISTED, PLAIN)])
    monkeypatch.setattr(layer_cli, "build_pipeline", lambda *a, **k: pipeline(**NEW))
    monkeypatch.setattr(layer_cli, "load_items", lambda path: [ASKED])
    out = tmp_path / "replay.json"
    args = ["layer-replay", str(run), "--system", str(SYSTEMS_DIR / "mock.yaml")]
    args += ["--layer", "configs/layer/full_v2.yaml", "--wrong-figures", "--out", str(out)]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, result.output
    assert (
        "1 answers" in result.output and "Wrong figures accepted (digit): 0 of 1" in result.output
    )
    (answer,) = json.loads(out.read_text(encoding="utf-8"))["saved-run"]["answers"]
    assert answer["item_id"] == "sumber-0901" and answer["calls_after"] == 1
    missing = CliRunner().invoke(app, [*args[:1], str(tmp_path / "no"), *args[2:]])
    assert missing.exit_code == 1 and "error:" in missing.output
