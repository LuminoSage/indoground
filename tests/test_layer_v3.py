"""Layer 0.3 around the report reader: prompts, checks, the layer's own words (SPEC 11)."""

from __future__ import annotations

import datetime as dt
from dataclasses import replace

import pytest
from layer_helpers import Script, chunk, never, pipeline
from pydantic import ValidationError

from indoground.io import read_items
from indoground.layer.config import LayerConfig
from indoground.layer.formatter import plain_text
from indoground.layer.pipeline import LayerInput, LayerResult
from indoground.layer.replay import replay_one
from indoground.layer.report_answer import check_answer, own_words
from indoground.layer.sums import read_report_request
from indoground.paths import SEED_FILE
from indoground.schema import ContextDoc, Generation

NOW = dt.datetime(2030, 11, 5, 15, 30, tzinfo=dt.UTC)
V2 = {"evidence": True, "company_search": True, "stop_at_sources": True}
V3 = V2 | {"report_reader": True, "second_reader": True}
QUESTION = "Berapa pendapatan Maju Jaya pada kuartal III 2030 saja?"


def asked(text: str, question: str = QUESTION) -> LayerInput:
    report = ContextDoc(
        doc_id="laporan",
        title="PT Maju Jaya Tbk: ringkasan kinerja",
        publisher="Data uji (fiktif)",
        text=text,
    )
    return LayerInput(question, "web", NOW, context_docs=(report,))


def system_of(script: Script, call: int = 0) -> str:
    return script.asked[call][0]["content"]


def body(result: LayerResult) -> str:
    return result.text.split("\n\nSumber:")[0]


def tools(result: LayerResult) -> dict[str, dict]:
    return {tool["tool"]: tool for tool in result.trace["tools"]}


# --- Settings -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "parts",
    [
        {"report_reader": True, "period_guard": False},
        {"second_reader": True, "report_reader": False},
    ],
)
def test_a_part_needs_its_stage(parts: dict[str, bool]) -> None:
    on = {"clock": True, "retrieval": True, "period_guard": True, "verifier": True}
    with pytest.raises(ValidationError, match="period guard|needs"):
        LayerConfig(name="x", formatter=True, **(on | parts))


@pytest.mark.parametrize("item", read_items(SEED_FILE), ids=lambda item: item.id)
def test_other_questions_keep_the_prompt_of_the_second_layer(item) -> None:  # noqa: ANN001
    if item.category == "periode":
        return
    question = LayerInput.of(item)
    second, third = (pipeline(**parts).prepare(question, never) for parts in (V2, V3))
    assert second.messages == third.messages


# --- Solved by code -----------------------------------------------------------------------------

TABLE = (
    "Ringkasan (dalam jutaan rupiah)\n"
    "- Pendapatan, 9 bulan yang berakhir 30 September 2030: 4.015.200\n"
    "- Pendapatan, 6 bulan yang berakhir 30 Juni 2030: 2.610.900"
)
RIGHT = "Pendapatan kuartal III 2030 sebesar Rp1.404,3 miliar [1]."


def test_a_table_is_read_and_the_model_is_asked_once() -> None:
    script = Script(RIGHT)
    result = pipeline(**V3).answer(asked(TABLE), script)
    assert "Rp4.015,2 miliar − Rp2.610,9 miliar = Rp1.404,3 miliar [1]" in system_of(script)
    assert body(result) == RIGHT
    assert result.trace["own_words"] is False and result.trace["retries"] == 0


def test_the_second_layer_does_not_read_it() -> None:
    result = pipeline(**V2).answer(asked(TABLE), script := Script(RIGHT, RIGHT))
    assert "kalkulator" not in system_of(script)
    assert "own_words" not in result.trace


def test_a_model_that_gives_up_twice_is_overruled() -> None:
    gives_up = "Maaf, angka kuartal III 2030 tidak ditemukan di sumber."
    result = pipeline(**V3).answer(asked(TABLE), Script(gives_up, gives_up))
    assert body(result).startswith("Pendapatan kuartal III 2030: Rp1.404,3 miliar [1].")
    assert "Hitungannya:" in result.text
    assert result.text.endswith("Sumber:\n[1] Data uji (fiktif)")
    assert result.trace["own_words"] is True
    assert result.trace["final_text"] == result.text


def test_own_words_are_plain_on_a_plain_text_channel() -> None:
    gives_up = "Maaf, angka kuartal III 2030 tidak ditemukan di sumber."
    question = replace(asked(TABLE), channel="plain_text")
    result = pipeline(**V3).answer(question, Script(gives_up, gives_up))
    assert result.trace["own_words"] is True and "Rp1.404,3 miliar" in result.text
    assert plain_text(body(result)) == body(result)


def test_the_direction_of_a_change() -> None:
    text = "Pendapatan semester I 2030 Rp90 miliar dan pada semester I 2029 Rp100 miliar."
    question = "Pendapatan Maju Jaya semester I 2030 naik atau turun berapa persen (YoY)?"
    wrong = "Pendapatan semester I 2030 naik 10% dibanding semester I 2029 [1]."
    right = "Pendapatan semester I 2030 turun 10% dibanding semester I 2029 [1]."
    result = pipeline(**V3).answer(asked(text, question), script := Script(wrong, right))
    assert "Arah perubahannya salah" in script.asked[1][-1]["content"]
    assert body(result) == right


# --- A proven gap -------------------------------------------------------------------------------

ONLY_NINE = "Pendapatan Maju Jaya mencapai Rp9,4 triliun pada sembilan bulan pertama 2030."


def test_a_gap_is_said_plainly() -> None:
    reply = (
        "Pendapatan kuartal III 2030 tidak ditemukan di sumber. Yang tertulis adalah Rp9,4 triliun"
        " untuk sembilan bulan pertama 2030 [1]."
    )
    result = pipeline(**V3).answer(asked(ONLY_NINE), script := Script(reply))
    assert "Angka itu tidak cukup untuk menghitung pendapatan kuartal III 2030." in system_of(
        script
    )
    assert "Jangan menghitung, memperkirakan, atau menebak" in system_of(script)
    assert body(result) == reply
    assert tools(result)["report_check"]["input"] == {"asked": "pendapatan kuartal III 2030"}


@pytest.mark.parametrize(
    "made_up",
    [
        "Pendapatan kuartal III 2030 adalah Rp9,4 triliun [1].",  # the total under another name
        "Tidak disebutkan langsung, tetapi kira-kira Rp3,1 triliun [1].",  # a guess
    ],
)
def test_a_made_up_figure_does_not_get_out(made_up: str) -> None:
    result = pipeline(**V3).answer(asked(ONLY_NINE), Script(made_up, made_up))
    assert body(result) == (
        "Maaf, pendapatan kuartal III 2030 tidak ditemukan di sumber yang tersedia.\n"
        "Pendapatan yang tertulis di sumber: sembilan bulan pertama 2030 Rp9,4 triliun [1]."
    )
    assert result.trace["own_words"] is True


def test_the_words_for_a_measure_that_is_not_there() -> None:
    question = "Berapa EBITDA Maju Jaya pada semester I 2030?"
    nonsense = "EBITDA semester I 2030 sebesar Rp1 triliun [1]."
    result = pipeline(**V3).answer(asked(ONLY_NINE, question), Script(nonsense, nonsense))
    assert body(result) == "Maaf, EBITDA semester I 2030 tidak ditemukan di sumber yang tersedia."


def test_a_library_report_is_never_called_complete() -> None:
    """The search shows some passages of it: the figure may stand in another one."""
    corpus = [chunk("maju-9m", ONLY_NINE, "PT Maju Jaya Tbk")]
    layer = pipeline(corpus=corpus, **V3)
    prepared = layer.prepare(LayerInput(QUESTION, "web", NOW), Script("TIDAK ADA"))
    assert prepared.gap is None and prepared.calculation is None and prepared.unsettled


def test_passages_of_a_library_report_do_not_ask_for_a_sum() -> None:
    """The other half of the sum may stand in a passage that the search left out."""
    corpus = [chunk("maju-9m", ONLY_NINE, "PT Maju Jaya Tbk")]
    script = Script("TIDAK ADA", "Pendapatan kuartal III 2030 tidak ditemukan di sumber.")
    pipeline(corpus=corpus, **V3).answer(LayerInput(QUESTION, "web", NOW), script)
    prompt = system_of(script, 1)
    assert "Jika jawabannya tidak ada di sumber" in prompt
    assert "hitung dari angka lain di sumber" not in prompt


# --- Open: the second reader and the model's own sum --------------------------------------------

ODD = (
    "Setelah penyesuaian, pendapatan 9M 2030 tercatat Rp9,4 triliun.\n"
    "Setelah penyesuaian, pendapatan kumulatif yang dilaporkan untuk 1H 2030 Rp6,1 triliun."
)
COPIED = (
    "9M 2030 | Rp9,4 triliun | pendapatan 9M 2030 tercatat Rp9,4 triliun\n"
    "1H 2030 | Rp6,1 triliun | pendapatan kumulatif yang dilaporkan untuk 1H 2030 Rp6,1 triliun"
)


def test_the_model_copies_and_code_calculates() -> None:
    script = Script(COPIED, "Pendapatan kuartal III 2030 sebesar Rp3,3 triliun [1].")
    result = pipeline(**V3).answer(asked(ODD), script)
    assert "Salin angka keuangan" in system_of(script)
    assert "= Rp9,4 triliun − Rp6,1 triliun = Rp3,3 triliun [1]" in system_of(script, 1)
    reader = tools(result)["second_reader"]
    assert reader["output"].splitlines()[0] == "9M-2030: 9400000000000 [1]"
    assert reader["reply"] == COPIED and reader["input"]["refused"] == []
    assert len(result.calls) == 2


def test_without_the_second_reader_the_model_is_asked_to_work_it_out() -> None:
    sum_shown = "Pendapatan kuartal III 2030 = Rp9,4 triliun − Rp6,1 triliun = Rp3,3 triliun [1]."
    layer = pipeline(**(V3 | {"second_reader": False}))
    result = layer.answer(asked(ODD), script := Script(sum_shown))
    prompt = system_of(script)
    assert (
        "hitung dari angka lain di sumber" in prompt
        and "Jika jawabannya tidak ada di sumber" not in prompt
    )
    assert body(result) == sum_shown
    assert result.trace["own_words"] is False


def test_a_reader_that_makes_something_up_changes_nothing() -> None:
    invented = "Q3 2030 | Rp3,5 triliun | pendapatan kuartal III 2030 tercatat Rp3,5 triliun"
    nothing = "Angka kuartal III 2030 tidak ditemukan di sumber."
    result = pipeline(**V3).answer(asked(ODD), script := Script(invented, nothing))
    assert "3,5" not in system_of(script, 1) and "kalkulator" not in system_of(script, 1)
    assert tools(result)["second_reader"]["input"]["refused"] == ["quote"]


@pytest.mark.parametrize("library", [True, False])
def test_nothing_is_left_of_a_sum_that_was_made_up(library: bool) -> None:
    """Without its figures, the sentence about the result of a sum says something untrue."""
    made_up = (
        "Pendapatan kuartal III 2030 tidak tertulis langsung di sumber [1].\n"
        "Pendapatan kuartal III 2030 = Rp1,1 triliun − Rp2,2 triliun = −Rp1,1 triliun [1].\n"
        "Hasilnya negatif, jadi data di sumber ini salah."
    )
    corpus = [chunk("maju-9m", ODD, "PT Maju Jaya Tbk")] if library else None
    question = LayerInput(QUESTION, "web", NOW) if library else asked(ODD)
    script = Script("TIDAK ADA", made_up, made_up)
    result = pipeline(**({"corpus": corpus} if library else {}), **V3).answer(question, script)
    assert body(result).startswith("Maaf, saya tidak menemukan jawaban yang didukung")
    assert "negatif" not in result.text and result.trace["own_words"] is False


def test_a_figure_from_the_report_stays_when_the_sum_goes() -> None:
    kept = "Pendapatan 9M 2030 tercatat Rp9,4 triliun [1]."
    answer = f"Pendapatan kuartal III 2030 tidak ditemukan. {kept} Perkiraannya Rp2,2 triliun [1]."
    result = pipeline(**V3).answer(asked(ODD), Script("TIDAK ADA", answer, answer))
    assert kept in result.text and "2,2" not in result.text


def test_a_sum_of_sums_is_followed() -> None:
    """Growth of a quarter: two differences first, then the change between them."""
    text = (
        "Setelah penyesuaian, pendapatan 9M 2030 Rp900 miliar, 1H 2030 Rp600 miliar, 9M 2029"
        " Rp800 miliar, dan 1H 2029 Rp550 miliar."
    )
    question = "Pendapatan Maju Jaya kuartal III 2030 naik berapa persen dari kuartal III 2029?"
    reply = (
        "Pendapatan kuartal III 2030 = Rp900 miliar − Rp600 miliar = Rp300 miliar [1].\n"
        "Pendapatan kuartal III 2029 = Rp800 miliar − Rp550 miliar = Rp250 miliar [1].\n"
        "Jadi pendapatan kuartal III 2030 naik 20% [1]."
    )
    parts = V3 | {"second_reader": False}
    result = pipeline(**parts).answer(asked(text, question), Script(reply))
    assert body(result) == reply and result.trace["retries"] == 0


def test_quotes_of_library_reports_stay_out_of_the_trace() -> None:
    corpus = [chunk("maju-9m", ODD, "PT Maju Jaya Tbk")]
    question = LayerInput(QUESTION, "web", NOW)
    script = Script(COPIED, "Pendapatan kuartal III 2030 sebesar Rp3,3 triliun [1].")
    result = pipeline(corpus=corpus, **V3).answer(question, script)
    reader = tools(result)["second_reader"]
    assert reader["reply"] is None
    assert "penyesuaian" not in str(result.trace["tools"])


# --- Replay -------------------------------------------------------------------------------------


@pytest.mark.parametrize("saved_reply", [True, False])
def test_a_replay_uses_the_saved_reading(saved_reply: bool) -> None:
    seed = read_items(SEED_FILE)[0]
    documents = list(asked(ODD).context_docs)
    item = seed.model_copy(
        update={"question": QUESTION, "channel": "web", "context_docs": documents}
    )
    layer = pipeline(**V3)
    script = Script(COPIED, "Pendapatan kuartal III 2030 sebesar Rp3,3 triliun [1].")
    prepared = layer.prepare(LayerInput.of(item), script)
    result = layer.finish(prepared, script)
    if not saved_reply:
        tools(result)["second_reader"]["reply"] = None
    saved = Generation(
        run_id="r",
        system_id="s",
        mode="layer",
        item_id=item.id,
        prompt_hash="0",
        messages=prepared.saved_messages(),
        output_text=result.text,
        trace=result.trace,
        created_at=NOW,
    )
    assert replay_one(layer, item, saved).status == ("same" if saved_reply else "new prompt")


# --- The check on its own -----------------------------------------------------------------------


def test_an_open_answer_about_another_period() -> None:
    request = read_report_request(QUESTION)
    assert request is not None
    assert check_answer("Pendapatan 9M 2030 sebesar Rp9,4 triliun.", request, None)
    assert check_answer("Pendapatan kuartal III 2030 Rp3 triliun.", request, None) == []


def test_own_words_pass_their_own_check() -> None:
    for text in (TABLE, ONLY_NINE):
        prepared = pipeline(**V3).prepare(asked(text), never)
        outcome = prepared.calculation or prepared.gap
        assert outcome is not None and prepared.request is not None
        assert check_answer(own_words(prepared.request, outcome), prepared.request, outcome) == []
