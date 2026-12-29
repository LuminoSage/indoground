"""Search, vectors, building and the retrieval test on a tiny made-up corpus.

No model and no network: a fake embedder stands in for `bge-m3`.
"""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Sequence
from pathlib import Path

import httpx
import numpy as np
import pytest
import yaml
from typer.testing import CliRunner

from indoground.cli import app
from indoground.corpus import cli as corpus_cli
from indoground.corpus.build import SNAPSHOT_FILE, VECTORS_FILE, build_chunks, read_chunks
from indoground.corpus.chunk import Chunk, ChunkSettings, period_words
from indoground.corpus.embed import (
    EmbedderSettings,
    EmbedError,
    OllamaEmbedder,
    VectorStore,
    text_key,
    unit_rows,
)
from indoground.corpus.evaluate import evaluate, render_markdown
from indoground.corpus.index import (
    CorpusIndex,
    FusionSettings,
    fuse,
    load_retrieval_config,
    tokenize,
)
from indoground.corpus.sources import CorpusConfig
from indoground.io import write_items
from indoground.paths import RETRIEVAL_FILE
from indoground.schema import Item

FUSION = FusionSettings(k=60, candidates=50)

# A made-up country's documents; the hosts only have to look official.
DOCS = {
    "gempa": (
        "Gempa di Pulau Contoh",
        "2030-01-05",
        "Gempa magnitudo 6,1 mengguncang Pulau Contoh.",
    ),
    "inflasi": ("Inflasi Desember 2029", "2030-01-02", "Inflasi tahunan tercatat 2,75 persen."),
    "maju-q3": ("Kinerja Maju Jaya triwulan III 2029", "2029-10-28", "Pendapatan Rp8.450 miliar."),
    "maju-1h": ("Kinerja Maju Jaya semester I 2029", "2029-07-28", "Pendapatan Rp5.100 miliar."),
    "libur": ("Hari libur nasional 2030", None, "Pemerintah menetapkan 17 hari libur nasional."),
}


def chunk(name: str) -> Chunk:
    title, published, text = DOCS[name]
    return Chunk(
        chunk_id=f"{name}#001",
        source_id=name,
        title=title,
        publisher="Badan Contoh",
        url=f"https://contoh.go.id/{name}",
        published=published,
        text=text,
    )


CHUNKS = [chunk(name) for name in DOCS]


class FakeEmbedder:
    """Two texts are close when they share a topic word."""

    model_id = "fake@1"
    topics = (
        ("gempa", "guncangan"),
        ("inflasi", "harga"),
        ("maju", "perusahaan"),
        ("libur", "cuti"),
    )

    def __init__(self) -> None:
        self.asked: list[str] = []

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        self.asked += texts
        rows = [
            [1.0 + 9 * any(w in t.lower() for w in topic) for topic in self.topics] for t in texts
        ]
        return unit_rows(np.array(rows))


def store(*texts: str) -> VectorStore:
    vectors = VectorStore("fake@1", {})
    vectors.fill(texts, FakeEmbedder())
    return vectors


def ids(hits) -> list[str]:
    return [hit.chunk.source_id for hit in hits]


# --- words and ranking ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "token"),
    [
        ("kuartal III 2026", "q3"),
        ("Triwulan ke-3", "q3"),
        ("kuartal ketiga", "q3"),
        ("Q3 2026", "q3"),
        ("third quarter / first half", "q3"),
        ("third quarter / first half", "1h"),
        ("semester I", "1h"),
        ("paruh pertama", "1h"),
        ("Rp1.539,2 triliun", "1.539,2"),
    ],
)
def test_tokens(text: str, token: str) -> None:
    assert token in tokenize(text)


@pytest.mark.parametrize(
    ("code", "token"),
    [("9M-2029", "q3"), ("1H-2029", "1h"), ("1H-2029", "q2"), ("Q1-2029", "q1"), ("FY-2029", "q4")],
)
def test_period_codes_become_words_people_search_for(code: str, token: str) -> None:
    assert {token, "2029"} <= set(tokenize(period_words(code)))


def test_period_words_need_a_number() -> None:
    assert tokenize("setiap kuartal dan semester") == ["setiap", "kuartal", "dan", "semester"]
    assert "3h" not in tokenize("semester III")


def test_fuse_adds_reciprocal_ranks() -> None:
    fused = dict(fuse([[7, 8], [8, 9]], k=60))
    assert fused[8] == pytest.approx(1 / 62 + 1 / 61)
    assert list(fused) == [8, 7, 9]


def test_keyword_search() -> None:
    index = CorpusIndex(CHUNKS, FUSION)
    assert ids(index.search("pendapatan Maju Jaya kuartal III 2029"))[0] == "maju-q3"
    assert ids(index.search("berapa inflasi Desember 2029?"))[0] == "inflasi"
    assert index.search("zzz qqq") == []
    assert len(index.search("contoh maju inflasi gempa libur", k=2)) == 2
    assert CorpusIndex([], FUSION).search("apa saja") == []


def test_a_nine_month_report_answers_a_question_about_the_third_quarter() -> None:
    def report(source: str, title: str, period: str | None, text: str) -> Chunk:
        return CHUNKS[0].model_copy(
            update={"source_id": source, "title": title, "period": period, "text": text}
        )

    chunks = [
        report("maju-9m", "Maju Jaya: 30 September 2029", "9M-2029", "Pendapatan Rp8.450 miliar."),
        report("maju-1h", "Maju Jaya: 30 Juni 2029", "1H-2029", "Pendapatan Rp5.100 miliar."),
        report("lain", "Ekonomi triwulan III 2029", None, "Ekonomi tumbuh 5 persen."),
    ]
    index = CorpusIndex(chunks, FUSION)
    assert ids(index.search("pendapatan Maju Jaya kuartal III 2029"))[0] == "maju-9m"
    assert ids(index.search("pendapatan Maju Jaya semester I 2029"))[0] == "maju-1h"


def test_a_word_found_in_half_of_the_documents_still_counts() -> None:
    index = CorpusIndex(CHUNKS[1:], FUSION)  # "maju" is in two of these four
    assert set(ids(index.search("maju"))) == {"maju-q3", "maju-1h"}


def test_published_by_hides_later_documents_but_keeps_undated_ones() -> None:
    index = CorpusIndex(CHUNKS, FUSION)
    found = ids(index.search("gempa inflasi libur kinerja", published_by=dt.date(2029, 12, 31)))
    assert set(found) == {"maju-q3", "maju-1h", "libur"}


def test_meaning_finds_what_keywords_miss_and_both_are_fused() -> None:
    question = "guncangan terbaru"
    vectors = store(*(c.search_text() for c in CHUNKS), question)
    index = CorpusIndex(CHUNKS, FUSION, vectors)
    assert index.search(question) == []
    vector = vectors.get(question)
    (best, *_) = index.search(question, mode="dense", vector=vector)
    assert best.chunk.source_id == "gempa" and (best.bm25_rank, best.dense_rank) == (None, 1)
    assert ids(index.search(question, mode="hybrid", vector=vector))[0] == "gempa"


def test_meaning_search_needs_a_vector_for_every_passage() -> None:
    partial = store(CHUNKS[0].search_text(), "tanya")
    index = CorpusIndex(CHUNKS, FUSION, partial)
    assert not index.has_dense
    with pytest.raises(ValueError, match="every passage"):
        index.search("tanya", mode="hybrid", vector=partial.get("tanya"))


# --- vectors --------------------------------------------------------------------------------


def test_vector_file_round_trip_and_no_repeated_work(tmp_path: Path) -> None:
    path = tmp_path / "index" / "v.npz"
    first = store("satu gempa", "dua inflasi")
    first.save(path)
    again = VectorStore.load(path)
    assert again is not None and again.model_id == "fake@1"
    np.testing.assert_allclose(again.get("satu gempa"), first.get("satu gempa"))
    embedder = FakeEmbedder()
    assert again.fill(["satu gempa", "tiga libur", "tiga libur"], embedder) == 1
    assert embedder.asked == ["tiga libur"]
    assert VectorStore.load(tmp_path / "tidak-ada.npz") is None


def test_vectors_of_different_models_are_never_mixed() -> None:
    other = VectorStore("other@2", {})
    with pytest.raises(EmbedError, match="other@2"):
        other.fill(["a"], FakeEmbedder())


def test_broken_vector_file(tmp_path: Path) -> None:
    (tmp_path / "v.npz").write_bytes(b"bukan npz")
    with pytest.raises(EmbedError):
        VectorStore.load(tmp_path / "v.npz")


SETTINGS = EmbedderSettings(
    model="bge-m3", model_file_sha256="ab" * 32, base_url="http://ollama.test", batch=2
)


def ollama(handler) -> OllamaEmbedder:
    client = httpx.Client(base_url=SETTINGS.base_url, transport=httpx.MockTransport(handler))
    return OllamaEmbedder(SETTINGS, client)


def test_ollama_embeds_in_batches_and_normalizes() -> None:
    sizes = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert request.url.path == "/api/embed" and body["truncate"] is False
        sizes.append(len(body["input"]))
        return httpx.Response(200, json={"embeddings": [[3.0, 4.0]] * len(body["input"])})

    vectors = ollama(handler).embed(["a", "b", "c"])
    assert sizes == [2, 1]
    np.testing.assert_allclose(vectors, [[0.6, 0.8]] * 3, rtol=1e-6)


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(500),
        httpx.Response(200, json={}),
        httpx.Response(200, json={"embeddings": []}),
        httpx.Response(200, json={"embeddings": [[0.0, 0.0]]}),
        httpx.ConnectError("mati"),
    ],
)
def test_ollama_failures_are_embed_errors(answer: object) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if isinstance(answer, Exception):
            raise answer
        assert isinstance(answer, httpx.Response)
        return answer

    with pytest.raises(EmbedError):
        ollama(handler).embed(["a"])


@pytest.mark.parametrize(
    ("status", "modelfile", "problem"),
    [
        (200, f"FROM /blobs/sha256-{'ab' * 32}", None),
        (200, "FROM x", "pinned"),
        (404, "", "no model"),
    ],
)
def test_ollama_model_must_be_the_pinned_file(status: int, modelfile: str, problem: str) -> None:
    embedder = ollama(lambda request: httpx.Response(status, json={"modelfile": modelfile}))
    if problem is None:
        embedder.check_model()
    else:
        with pytest.raises(EmbedError, match=problem):
            embedder.check_model()


# --- build and evaluate ---------------------------------------------------------------------


def corpus_yaml(snapshot: str = "2030-02-01") -> dict:
    return {
        "snapshot": snapshot,
        "sources": [
            {
                "id": name,
                "title": title,
                "publisher": "Badan Contoh",
                "url": f"https://contoh.go.id/{name}",
                "type": "html",
                "license_note": "test",
                "added_by": "code",
            }
            | ({"published": dt.date.fromisoformat(published)} if published else {})
            for name, (title, published, _) in DOCS.items()
        ],
    }


def save_raw(raw: Path, name: str, html: str, fetched: str = "2030-01-31T00:00:00+00:00") -> None:
    from indoground.io import sha256_file

    raw.mkdir(parents=True, exist_ok=True)
    path = raw / f"{name}.html"
    path.write_text(html, encoding="utf-8")
    meta = {"sha256": sha256_file(path), "fetched_at": fetched}
    (raw / f"{name}.meta.json").write_text(json.dumps(meta), encoding="utf-8")


@pytest.fixture
def corpus(tmp_path: Path) -> Path:
    for name, (title, _, text) in DOCS.items():
        if name != "libur":
            save_raw(tmp_path / "corpus" / "raw", name, f"<h1>{title}</h1><p>{text}</p>")
    (tmp_path / "corpus.yaml").write_text(yaml.safe_dump(corpus_yaml()), encoding="utf-8")
    write_items(
        tmp_path / "items.jsonl",
        [item(1, "gempa"), item(2, "maju-q3", "maju-1h"), item(3, "libur")],
    )
    return tmp_path


QUESTIONS = {1: "Berapa kekuatan gempa Pulau Contoh?", 2: "Pendapatan Maju Jaya?", 3: "Hari libur?"}


def item(number: int, *sources: str) -> Item:
    return Item.model_validate(
        {
            "id": f"sumber-{number:04d}",
            "category": "sumber",
            "status": "ready",
            "question": QUESTIONS[number],
            "channel": "web",
            "now_utc": None,
            "context_docs": [],
            "gold": {"type": "facts", "key_facts": ["fakta"], "acceptable_domains": ["go.id"]},
            "checks": ["facts_supported"],
            "modes": ["closed", "layer"],
            "as_of": "2030-01-10",
            "tags": [],
            "difficulty": 1,
            "provenance": {
                "method": "official_source",
                "sources": [
                    {"url": f"https://contoh.go.id/{s}", "title": s, "publisher": "Badan Contoh"}
                    for s in sources
                ],
                "verified_by": "tester",
                "verified_on": "2030-01-10",
            },
        }
    )


def run(root: Path, *args: str):
    options = ["--corpus-dir", str(root / "corpus")]
    if args[0] in ("build", "eval"):
        options += ["--config", str(root / "corpus.yaml"), "--items", str(root / "items.jsonl")]
    if args[0] in ("embed", "check"):
        options += ["--items", str(root / "items.jsonl")]
    return CliRunner().invoke(app, ["corpus", *args, *options])


def test_build_search_and_eval_from_the_command_line(corpus: Path) -> None:
    built = run(corpus, "build")
    assert built.exit_code == 0, built.output
    assert "4 documents, 4 passages" in built.output and "not saved yet (1): libur" in built.output
    snapshot = json.loads((corpus / "corpus" / SNAPSHOT_FILE).read_text(encoding="utf-8"))
    assert snapshot["snapshot"] == "2030-02-01" and snapshot["missing"] == ["libur"]
    assert snapshot["documents"]["gempa"]["saved_on"] == "2030-01-31"

    found = run(corpus, "search", "pendapatan Maju Jaya triwulan III", "--k", "2")
    assert found.exit_code == 0 and "Keywords (BM25), the passages have no vectors" in found.output
    assert found.output.index("maju-q3#001") < found.output.index("maju-1h#001")

    out = corpus / "report"
    tested = run(corpus, "eval", "--out", str(out))
    assert tested.exit_code == 0, tested.output
    assert "100.0% (2/2)" in tested.output and "sumber-0003" in tested.output
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["modes"] == ["bm25"] and report["not_counted"] == ["sumber-0003"]


def test_output_survives_a_console_that_cannot_show_a_character(corpus: Path) -> None:
    save_raw(corpus / "corpus" / "raw", "gempa", "<p>\u25cf Gempa magnitudo 6,1.</p>")
    run(corpus, "build")
    options = ["corpus", "search", "gempa", "--corpus-dir", str(corpus / "corpus")]
    result = CliRunner(charset="cp1252").invoke(app, options)
    assert result.exit_code == 0 and "? Gempa magnitudo 6,1" in result.output


def test_embed_then_search_with_both(corpus: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class Served(FakeEmbedder):
        def check_model(self) -> None: ...

    monkeypatch.setattr(corpus_cli.OllamaEmbedder, "create", lambda settings: Served())
    run(corpus, "build")
    embedded = run(corpus, "embed")
    assert embedded.exit_code == 0 and "7 new vectors" in embedded.output
    assert (corpus / "corpus" / VECTORS_FILE).is_file()
    assert "Both (fused)" in run(corpus, "search", "guncangan").output
    assert "--keywords-only" in run(corpus, "search", "gempa", "--keywords-only").output
    assert "Both (fused)" in run(corpus, "eval").output

    # A changed document has a passage without a vector: keywords only until it is embedded.
    save_raw(corpus / "corpus" / "raw", "gempa", "<p>Gempa magnitudo 6,2 (dimutakhirkan).</p>")
    run(corpus, "build")
    assert "the passages have no vectors" in run(corpus, "search", "gempa").output


def test_check_stops_a_run_that_would_search_by_keywords_only(
    corpus: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Served(FakeEmbedder):
        def check_model(self) -> None: ...

    monkeypatch.setattr(corpus_cli.OllamaEmbedder, "create", lambda settings: Served())
    assert run(corpus, "check").exit_code == 1  # nothing built
    run(corpus, "build")
    assert "no vectors" in run(corpus, "check").output
    run(corpus, "embed", "--no-questions")
    assert "3 of 3 questions have no vector" in run(corpus, "check").output
    run(corpus, "embed")
    good = run(corpus, "check")
    assert good.exit_code == 0 and "4 passages and 3 questions" in good.output

    digest = good.output.split("sha256: ")[1].strip()
    assert run(corpus, "check", "--sha256", digest).exit_code == 0
    save_raw(corpus / "corpus" / "raw", "gempa", "<p>Gempa magnitudo 6,2 (dimutakhirkan).</p>")
    run(corpus, "build")
    assert "1 of 4 passages have no vector" in run(corpus, "check").output
    other = run(corpus, "check", "--sha256", digest)
    assert other.exit_code == 1 and "another version of the passages" in other.output

    monkeypatch.setattr(Served, "model_id", "another@model")
    assert "not another@model" in run(corpus, "check").output


def test_search_and_eval_without_a_corpus_say_what_to_run(corpus: Path) -> None:
    result = run(corpus, "search", "gempa")
    assert result.exit_code == 1 and "corpus build" in result.output
    empty = CliRunner().invoke(
        app,
        [
            "corpus",
            "build",
            "--config",
            str(corpus / "corpus.yaml"),
            "--corpus-dir",
            str(corpus / "x"),
        ]
        + ["--items", str(corpus / "items.jsonl")],
    )
    assert empty.exit_code == 1 and "corpus fetch" in empty.output


def test_snapshot_freezes_the_corpus(corpus: Path) -> None:
    raw = corpus / "corpus" / "raw"
    save_raw(raw, "gempa", "<p>Berita baru.</p>", fetched="2030-02-02T00:00:00+00:00")
    config = CorpusConfig.model_validate(corpus_yaml())
    result = build_chunks(config, raw, ChunkSettings())
    assert "after the snapshot" in result.failed["gempa"] and "gempa" not in result.documents

    (corpus / "corpus.yaml").write_text(yaml.safe_dump(corpus_yaml("2030-01-06")), encoding="utf-8")
    refused = run(corpus, "build")
    assert refused.exit_code == 1 and "as_of 2030-01-10 is after the snapshot" in refused.output


def test_page_without_text_is_reported_not_indexed(corpus: Path) -> None:
    save_raw(corpus / "corpus" / "raw", "libur", "<div id='app'></div><script>x()</script>")
    built = run(corpus, "build")
    assert "failed   libur  no text on the page" in built.output
    assert "libur" not in {c.source_id for c in read_chunks(corpus / "corpus")}


def test_evaluate_counts_any_source_and_every_source() -> None:
    config = CorpusConfig.model_validate(corpus_yaml())
    index = CorpusIndex(CHUNKS, FUSION)
    report = evaluate([item(1, "gempa"), item(2, "maju-q3", "maju-1h")], index, config, k=1)
    rows = {row.item_id: row for row in report.rows}
    assert rows["sumber-0001"].hit and rows["sumber-0001"].every_source
    assert rows["sumber-0002"].hit and not rows["sumber-0002"].every_source
    assert report.recall("bm25") == (2, 2) and report.recall("bm25", "terkini") == (0, 0)
    assert "50.0% (1/2)" in render_markdown(report)


def test_pinned_retrieval_settings_load() -> None:
    settings = load_retrieval_config(RETRIEVAL_FILE)
    assert (settings.passages.words, settings.passages.overlap, settings.fusion.k) == (350, 50, 60)
    assert text_key("a") != text_key("b")
