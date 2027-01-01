"""The layer end to end with scripted models (SPEC 11)."""

from __future__ import annotations

import datetime as dt

import numpy as np
import pytest
from layer_helpers import CORPUS, FUSION, Script, StubNli, chunk, never, pipeline

from indoground.checks.citations import no_fabricated_url
from indoground.corpus.embed import EmbedError, VectorStore, text_key
from indoground.corpus.index import CorpusIndex
from indoground.corpus.sources import load_corpus_config
from indoground.io import read_items
from indoground.layer.config import load_layer_config
from indoground.layer.formatter import source_list
from indoground.layer.passages import Passage, document_chunk
from indoground.layer.pipeline import LayerInput, estimate_tokens
from indoground.layer.retrieval import Retriever
from indoground.parse_id import find_urls
from indoground.paths import CORPUS_FILE, LAYERS_DIR, SEED_FILE
from indoground.prompting import build_messages
from indoground.schema import ContextDoc, Evidence, Extraction, Generation

SEEDS = read_items(SEED_FILE)
NOW = dt.datetime(2030, 11, 5, 15, 30, tzinfo=dt.UTC)
INFLATION = LayerInput("Berapa inflasi tahunan Oktober 2030 menurut BPS?", "web", NOW)


def system_of(messages: list[dict[str, str]]) -> str:
    return messages[0]["content"]


# --- Setups ---------------------------------------------------------------------------------


def test_the_seven_setups() -> None:
    stages = ("clock", "retrieval", "period_guard", "verifier", "formatter")
    setups = {p.stem: load_layer_config(p) for p in LAYERS_DIR.glob("*.yaml")}
    on = {name: [s for s in stages if getattr(c, s)] for name, c in setups.items()}
    assert on == {
        "base": [],
        "clock": ["clock"],
        "clock_formatter": ["clock", "formatter"],
        "retrieval_verifier": ["retrieval", "verifier"],
        "full": list(stages),
        "full_v2": list(stages),
        "full_v3": list(stages),
    }
    second = ("evidence", "company_search", "stop_at_sources")
    third = ("report_reader", "second_reader")
    for parts, users in ((second, {"full_v2", "full_v3"}), (third, {"full_v3"})):
        assert {n for n, c in setups.items() if any(getattr(c, part) for part in parts)} == users
        assert all(getattr(setups[user], part) for user in users for part in parts)
    assert {(c.top_k, c.max_retries) for c in setups.values()} == {(5, 1)}


OFF = {"clock": False, "retrieval": False, "period_guard": False, "verifier": False}


@pytest.mark.parametrize("item", SEEDS, ids=lambda item: item.id)
def test_without_stages_the_prompt_is_the_baseline(item) -> None:  # noqa: ANN001
    layer = pipeline(**OFF, formatter=False)
    result = layer.answer(LayerInput.of(item), script := Script("Jawaban [1](https://a.id/b)."))
    mode = "context" if item.context_docs else "closed"
    assert script.asked == [build_messages(item, mode, "native")]
    assert result.text == "Jawaban [1](https://a.id/b)."  # and the answer is left alone
    assert result.trace["retrieved_urls"] is None


def test_questions_the_layer_cannot_help_keep_the_baseline_prompt() -> None:
    item = next(i for i in SEEDS if i.category == "format")
    layer = pipeline()
    assert layer.prepare(LayerInput.of(item), never).messages == build_messages(
        item, "closed", "native"
    )


def test_the_gold_answer_never_reaches_the_layer() -> None:
    item = next(i for i in SEEDS if i.category == "periode")
    other = item.model_copy(
        update={"gold": item.gold.model_copy(update={"value": 1.0}), "tags": ["x"], "checks": []}
    )
    assert LayerInput.of(item) == LayerInput.of(other)
    assert not hasattr(LayerInput.of(item), "gold")
    assert not hasattr(LayerInput.of(item), "category")


# --- Clock ----------------------------------------------------------------------------------


def test_the_clock_result_is_in_the_prompt_and_the_trace() -> None:
    asked = LayerInput("Sekarang jam berapa di Jayapura?", "web", NOW)
    result = pipeline().answer(asked, script := Script("Pukul 00.30 WIT."))
    line = "Jayapura (Papua, WIT, UTC+9): Rabu, 6 November 2030, 00.30 WIT"
    system = system_of(script.asked[0])
    assert line in system and "[clock]" not in system
    assert "UTC server" not in system and "2030-11-05T15:30" not in system  # nothing to convert
    assert "Sumber:" not in system and "\n\n\n" not in system
    assert result.trace["intents"] == ["time_now"]
    assert [t["tool"] for t in result.trace["tools"]] == ["clock"]
    assert result.trace["tools"][0]["output"] == line
    assert result.text == "Pukul 00.30 WIT."


# --- Sources --------------------------------------------------------------------------------


def test_an_answer_from_sources() -> None:
    reply = "Inflasi tahunan Oktober 2030 sebesar 2,71 persen [1]."
    result = pipeline().answer(INFLATION, script := Script(reply))
    system = system_of(script.asked[0])
    assert "[1] Inflasi Oktober (Badan Contoh, 2030-11-03)" in system
    assert "{" not in system and "[sources]" not in system
    assert result.text == (
        f"{reply}\n\nSumber:\n[1] Badan Contoh, 3 November 2030:"
        " https://contoh.example/inflasi-oktober"
    )
    trace = result.trace
    assert trace["retrieved"][0]["chunk_id"] == "inflasi-oktober#001"
    assert trace["retrieved"][0]["score"] > 0
    assert trace["retrieved_urls"][0] == "https://contoh.example/inflasi-oktober"
    assert (trace["retries"], trace["used_attempt"], trace["unresolved"]) == (0, 1, [])
    assert trace["final_text"] == result.text


def test_a_rejected_answer_is_asked_again_once() -> None:
    good = "Inflasi tahunan sebesar 2,71 persen [1]."
    script = Script("Inflasi tahunan sebesar 9,9 persen [1].", good)
    result = pipeline().answer(INFLATION, script)
    first, second = script.asked
    assert first[0] == second[0]  # the same sources
    note = second[-1]["content"]
    assert note.startswith(INFLATION.question) and "9,9 persen" in note
    assert result.text.startswith(good)
    assert (result.trace["retries"], result.trace["used_attempt"]) == (1, 2)
    assert len(result.calls) == 2


def test_what_stays_wrong_is_dropped() -> None:
    bad = "Inflasi tahunan sebesar 2,71 persen [1]. Harga beras naik 9,9 persen [1]."
    result = pipeline().answer(INFLATION, Script(bad, bad))
    assert result.text.startswith("Inflasi tahunan sebesar 2,71 persen [1].\n\nSumber:")
    assert "9,9" not in result.text
    (problem,) = result.trace["unresolved"]
    assert problem.startswith("Angka ini tidak ada di sumber: 9,9 persen.")


def test_when_nothing_is_left_the_answer_says_so() -> None:
    result = pipeline().answer(INFLATION, Script("Naik 9,9 persen [1].", "Naik 8,8 persen [1]."))
    assert result.text == (
        "Maaf, saya tidak menemukan jawaban yang didukung oleh sumber resmi yang tersedia."
        " Silakan cek langsung ke Badan Contoh."
    )


def test_the_better_attempt_is_used() -> None:
    script = Script("Naik 2,71 persen [1]. Lalu 9,9 persen [1].", "Naik 8,8% [1]. Lalu 7,7% [1].")
    result = pipeline().answer(INFLATION, script)
    assert result.trace["used_attempt"] == 1 and result.text.startswith("Naik 2,71 persen [1].")


def test_a_contradicted_sentence_is_sent_back() -> None:
    nli = StubNli(contradicted=["menurun"])
    script = Script("Harga menurun tajam [1].", "Inflasi 2,71 persen [1].")
    result = pipeline(nli).answer(INFLATION, script)
    assert '"Harga menurun tajam."' in script.asked[1][-1]["content"]
    assert result.text.startswith("Inflasi 2,71 persen [1].")


def test_an_answer_without_marks_is_sent_back() -> None:
    script = Script("Inflasi 2,71 persen.", "Inflasi 2,71 persen [1].")
    assert pipeline().answer(INFLATION, script).trace["retries"] == 1
    # Declining needs no mark.
    declined = pipeline().answer(INFLATION, Script("Data tersebut tidak ditemukan di sumber."))
    assert declined.trace["retries"] == 0
    assert declined.text == "Data tersebut tidak ditemukan di sumber."


def test_invented_links_and_the_models_own_list_are_removed() -> None:
    reply = (
        "Inflasi 2,71 persen [1][8]. Lihat https://palsu.example/x\n\n"
        "**Sumber:**\n- [1] Badan Contoh, https://palsu.example/y\n- [2] Lainnya"
    )
    result = pipeline().answer(INFLATION, Script(reply))
    assert result.text == (
        "Inflasi 2,71 persen [1]. Lihat\n\nSumber:\n"
        "[1] Badan Contoh, 3 November 2030: https://contoh.example/inflasi-oktober"
    )
    assert result.trace["removed_urls"] == ["https://palsu.example/x"]
    assert result.trace["attempts"][0]["output"] == reply  # the trace keeps what the model wrote


def test_sources_named_only_in_the_models_own_list() -> None:
    reply = "Inflasi tahunan 2,71 persen.\n\nSumber: [1]"
    result = pipeline().answer(INFLATION, Script(reply, reply))
    assert result.trace["retries"] == 1  # it is asked for marks in the text once
    assert result.text == (
        "Inflasi tahunan 2,71 persen.\n\nSumber:\n"
        "[1] Badan Contoh, 3 November 2030: https://contoh.example/inflasi-oktober"
    )


STUCK = {
    "marks": "[1] " * 900,
    "own list": "Naik.\nSumber: " + "[1] a " * 40 + "\nlagi",
    "long list": "Naik.\nSumber:\n" + "- [1] a\n" * 200 + "z",
    "fractions": "\\frac{" * 700,
    "powers": "x^{" * 900,
    "roots": "$" + "\\sqrt{" * 700 + "$",
    "dollars": "$" * 3000,
    "stars": "**a" * 1000,
    "links": "[a](https://a.id/x)" * 150,
    "brackets": "[a](" * 900,
    "table": "|a|b|\n|---|---|\n" + "|1|2|\n" * 300,
    "numbers": "1,1." * 700,
    "figures": "Laba bersih kuartal I 2030 Rp1 miliar " * 60,
}


@pytest.mark.parametrize("channel", ["web", "plain_text"])
@pytest.mark.parametrize("name", STUCK)
def test_a_model_that_repeats_itself_neither_hangs_nor_crashes(name: str, channel: str) -> None:
    asked = LayerInput(INFLATION.question, channel, NOW)
    result = pipeline().answer(asked, Script(STUCK[name], STUCK[name]))
    assert result.trace["final_text"] == result.text


def test_no_sources_found() -> None:
    result = pipeline(corpus=[]).answer(INFLATION, script := Script("Tidak ditemukan."))
    assert "Tidak ada sumber resmi yang ditemukan" in system_of(script.asked[0])
    assert result.text == "Tidak ditemukan." and result.trace["retrieved_urls"] == []


def test_passages_that_do_not_fit_are_left_out() -> None:
    long = [
        chunk(f"inflasi-{n}", "Inflasi tahunan Oktober 2030. " + "kata " * 400) for n in range(5)
    ]
    layer = pipeline(corpus=long, context_tokens=3000)
    prepared = layer.prepare(INFLATION, never)
    assert prepared.found is not None and len(prepared.found.passages) == 5
    assert 0 < len(prepared.passages) < 5
    prompt = " ".join(m["content"] for m in prepared.messages)
    assert estimate_tokens(prompt) + layer.max_tokens < 3000
    result = layer.finish(prepared, Script("Inflasi tidak ditemukan."))
    assert result.trace["in_prompt"] == [p.number for p in prepared.passages]


def test_plain_text_channel() -> None:
    asked = LayerInput(INFLATION.question, "plain_text", NOW)
    reply = "## Inflasi\n**Inflasi** $2{,}71\\%$ [1]."
    assert pipeline().answer(asked, Script(reply)).text == (
        "Inflasi\nInflasi 2,71% [1].\n\nSumber:\n"
        "[1] Badan Contoh, 3 November 2030: https://contoh.example/inflasi-oktober"
    )
    web = pipeline().answer(INFLATION, Script(reply.replace("$2{,}71\\%$", "2,71%")))
    assert web.text.startswith("## Inflasi\n**Inflasi** 2,71% [1].")


# --- Calculator and period guard ------------------------------------------------------------

REPORT = ContextDoc(
    doc_id="laporan",
    title="PT Maju Jaya Tbk: laporan sembilan bulan 2030",
    publisher="Data uji (fiktif)",
    text=(
        "Pendapatan Maju Jaya mencapai Rp9,4 triliun pada sembilan bulan pertama 2030."
        " Pada semester I 2030 pendapatan Maju Jaya mencapai Rp6,1 triliun."
    ),
)
QUARTER = LayerInput(
    "Berapa pendapatan Maju Jaya pada kuartal III 2030?", "web", NOW, context_docs=(REPORT,)
)


def test_the_calculation_is_in_the_prompt_and_guards_the_answer() -> None:
    script = Script(
        "Pendapatan kuartal III 2030 sebesar Rp9,4 triliun [1].",
        "Pendapatan kuartal III 2030 sebesar Rp3,3 triliun [1].",
    )
    result = pipeline().answer(QUARTER, script)
    working = "= Rp9,4 triliun − Rp6,1 triliun = Rp3,3 triliun [1]"
    assert working in system_of(script.asked[0])
    assert "hasil hitungan untuk kuartal III 2030: Rp3,3 triliun" in script.asked[1][-1]["content"]
    # An item's own document has no link: it is named without one.
    assert result.text == (
        "Pendapatan kuartal III 2030 sebesar Rp3,3 triliun [1].\n\nSumber:\n[1] Data uji (fiktif)"
    )
    calculator = result.trace["tools"][-1]
    assert calculator["tool"] == "calculator"
    assert calculator["input"] == {"metric": "pendapatan", "period": "Q3-2030", "base": None}


def test_without_the_guard_there_is_no_calculation() -> None:
    reply = "Pendapatan sebesar Rp9,4 triliun [1]."
    result = pipeline(period_guard=False).answer(QUARTER, script := Script(reply))
    assert "kalkulator" not in system_of(script.asked[0]) and result.trace["retries"] == 0


# --- Router fallback ------------------------------------------------------------------------


def test_the_model_routes_what_the_rules_do_not_know() -> None:
    asked = LayerInput("Bikinin pantun buat temen dong", "web", NOW)
    layer = pipeline()
    result = layer.answer(asked, script := Script("umum", "Pergi ke pasar."))
    assert result.trace["routed_by"] == "model" and len(script.asked) == 2
    assert len(result.calls) == 2


# --- Search ---------------------------------------------------------------------------------


class FakeEmbedder:
    model_id = "fake"

    def __init__(self, broken: bool = False) -> None:
        self.broken, self.asked = broken, 0

    def embed(self, texts) -> np.ndarray:  # noqa: ANN001
        self.asked += 1
        if self.broken:
            raise EmbedError("no server")
        return np.stack([self.vector(text) for text in texts])

    @staticmethod
    def vector(text: str) -> np.ndarray:
        row = np.array([1.0 if "September" in text else 0.1, 0.5, 0.2], dtype=np.float32)
        return row / np.linalg.norm(row)


def _retriever(embedder: FakeEmbedder | None) -> Retriever:
    vectors = {text_key(c.search_text()): FakeEmbedder.vector(c.search_text()) for c in CORPUS}
    index = CorpusIndex(CORPUS, FUSION, VectorStore("fake", vectors))
    return Retriever(index, embedder)


def test_search_by_meaning_embeds_what_is_missing_once() -> None:
    embedder = FakeEmbedder()
    retriever = _retriever(embedder)
    for _ in range(2):
        assert retriever.search(INFLATION.question).mode == "hybrid"
    assert embedder.asked == 1


@pytest.mark.parametrize("embedder", [None, FakeEmbedder(broken=True)])
def test_search_falls_back_to_keywords(embedder: FakeEmbedder | None) -> None:
    retriever = _retriever(embedder)
    for _ in range(2):
        assert retriever.search(INFLATION.question).mode == "bm25"
    assert embedder is None or embedder.asked == 1  # a missing server is asked once


def test_documents_of_the_question_come_first() -> None:
    retriever = Retriever(CorpusIndex(CORPUS, FUSION))
    page = CORPUS[0]
    same = ContextDoc(
        doc_id="sama", title="Inflasi", publisher="Badan", text="Inflasi.", source_url=page.url
    )
    found = retriever.search(INFLATION.question, [REPORT, same], 3)
    assert [p.chunk_id for p in found.passages][:2] == ["doc:laporan", "doc:sama"]
    assert [row["score"] is None for row in found.trace()] == [True, True, False]
    # The library's copy of an attached page would say the same thing twice.
    assert page.chunk_id not in {p.chunk_id for p in found.passages}
    # Attached documents are never dropped for the library's sake.
    assert len(retriever.search(INFLATION.question, [REPORT, same], 1).passages) == 2
    assert all("doc:" not in p.chunk_id for p in retriever.search(INFLATION.question).passages)


# --- Links ----------------------------------------------------------------------------------


def test_every_corpus_link_survives_the_source_list() -> None:
    sources = load_corpus_config(CORPUS_FILE).sources
    assert sources
    for source in sources:
        passage = Passage(1, "c", source.title, source.publisher, source.url, source.published, "x")
        assert [u.url for u in find_urls(source_list([passage]))] == [source.url]


def _link_check(retrieved: list[str] | None, status: dict) -> str:
    item = next(i for i in SEEDS if i.category == "sumber")
    generation = Generation(
        run_id="r", system_id="s", mode="layer", item_id=item.id, prompt_hash="h", messages=[],
        output_text="x", trace={"retrieved_urls": retrieved}, created_at=NOW,
    )  # fmt: skip
    evidence = Evidence(url_status=status)
    extraction = Extraction(urls=["https://contoh.example/a"], evidence=evidence)
    return no_fabricated_url(item, generation, extraction).status


def test_links_of_a_setup_without_search_are_looked_up() -> None:
    link = "https://contoh.example/a"
    assert _link_check([link], {}) == "pass"
    assert _link_check([], {link: "ok"}) == "fail"  # the search ran and did not return it
    assert _link_check(None, {link: "ok"}) == "pass"
    assert _link_check(None, {link: "fabricated"}) == "fail"
    assert _link_check(None, {}) == "unknown"


def test_a_document_becomes_a_passage() -> None:
    passage = Passage.of(3, document_chunk(REPORT))
    assert passage.url is None and passage.prompt_text().startswith("[3] PT Maju Jaya Tbk")
