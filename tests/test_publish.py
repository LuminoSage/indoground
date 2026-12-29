"""Published copies of runs hold no long stretch of the documents (SPEC 12)."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from indoground.cli import app
from indoground.io import sha256_file
from indoground.publish import COPIED_WORDS, Passages, note, without_passages
from indoground.runstore import read_generations, write_generations
from indoground.schema import Generation

cli = CliRunner()
WORDS = [f"kata{n}" for n in range(120)]
PASSAGE = " ".join(WORDS)
PASSAGES = Passages({"dok#001": PASSAGE, "dok#002": "Teks lain yang tidak disalin. " * 20})
KNOWN = PASSAGES.known


def generation(item_id: str = "sumber-0001", text: str = "Jawaban [1].", **changes) -> Generation:
    fields = {
        "run_id": "r1",
        "system_id": "mock",
        "mode": "layer",
        "item_id": item_id,
        "prompt_hash": "h",
        "messages": [{"role": "user", "content": "Tanya?"}],
        "output_text": text,
        "trace": {"attempts": [{"output": text, "decisions": []}], "retries": 0},
        "created_at": dt.datetime(2026, 12, 29, tzinfo=dt.UTC),
    }
    return Generation(**(fields | changes))


def test_a_copied_passage_is_replaced_by_its_name() -> None:
    text = f"Nilainya 5,05% [1].\n\nSumber:\n[1] BPS\n{PASSAGE}\nSekian."
    cleaned, removed = without_passages(text, KNOWN)
    assert cleaned == f"Nilainya 5,05% [1].\n\nSumber:\n[1] BPS\n{note('dok#001')}\nSekian."
    assert removed == {"dok#001": len(WORDS)}


def test_case_and_punctuation_do_not_hide_a_copy() -> None:
    copied = ", ".join(word.upper() for word in WORDS[10:80]) + "."
    assert without_passages(copied, KNOWN) == (f"{note('dok#001')}.", {"dok#001": 70})


@pytest.mark.parametrize(("count", "stays"), [(COPIED_WORDS - 1, True), (COPIED_WORDS, False)])
def test_a_quoted_sentence_stays(count: int, stays: bool) -> None:
    text = " ".join(WORDS[:count])
    assert (without_passages(text, KNOWN)[0] == text) is stays


def test_two_copies_in_one_text() -> None:
    text = f"{PASSAGE} lalu {' '.join(WORDS[50:])}"
    cleaned, removed = without_passages(text, KNOWN)
    assert cleaned == f"{note('dok#001')} lalu {note('dok#001')}"
    assert removed == {"dok#001": 120 + 70}


@pytest.mark.parametrize("text", ["", "Halo.", " ".join(f"lain{n}" for n in range(200))])
def test_other_text_is_untouched(text: str) -> None:
    assert without_passages(text, KNOWN) == (text, {})


def test_the_trace_is_cleaned_too_sentence_by_sentence() -> None:
    """The checker stores each sentence of an answer apart, too short to be found alone."""
    sentences = [" ".join(WORDS[n : n + 20]) for n in range(0, 120, 20)]
    decisions = [{"sentence": s, "supported": True, "entailment": 0.5} for s in sentences]
    pasted = f"Jawaban [1]. {PASSAGE}"
    trace = {"attempts": [{"output": pasted, "decisions": decisions}], "retries": 0}
    cleaned, copied = PASSAGES.clean(generation(text=pasted, trace=trace))
    assert copied == {"dok#001"} and "kata" not in cleaned.model_dump_json()
    assert cleaned.output_text == f"Jawaban [1]. {note('dok#001')}"
    assert cleaned.trace is not None and cleaned.trace["retries"] == 0
    kept = cleaned.trace["attempts"][0]["decisions"]
    assert [d["sentence"] for d in kept] == [note("dok#001")] * 6 and kept[0]["supported"]


def test_short_quotes_alone_change_nothing() -> None:
    quoted = generation(text=" ".join(WORDS[:20]))
    assert PASSAGES.clean(quoted) == (quoted, set())


# --- The command ----------------------------------------------------------------------------


@pytest.fixture
def corpus_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "corpus"
    folder.mkdir()
    chunk = {
        "chunk_id": "dok#001",
        "source_id": "dok",
        "title": "Judul",
        "publisher": "BPS",
        "url": "https://www.bps.go.id/a",
        "published": "2026-01-01",
        "text": PASSAGE,
    }
    line = json.dumps(chunk) + "\n"
    (folder / "chunks.jsonl").write_text(line, encoding="utf-8", newline="\n")
    return folder


def scored_run(tmp_path: Path, corpus_dir: Path, corpus: bool = True) -> Path:
    folder = tmp_path / "runs" / "r1"
    folder.mkdir(parents=True)
    write_generations(
        folder / "generations.jsonl",
        [generation(), generation("sumber-0002", f"Jawaban [1]. {PASSAGE}")],
    )
    (folder / "scores.jsonl").write_text('{"score": 1.0}\n', encoding="utf-8")
    (folder / "log.txt").write_text("log\n", encoding="utf-8")
    counts = {"selected": 2, "new": 2, "cached": 0, "resumed": 0, "errors": 0}
    used = {"chunks_sha256": sha256_file(corpus_dir / "chunks.jsonl")} if corpus else None
    manifest = {
        "run_id": "r1",
        "system": {"system_id": "mock"},
        "mode": "layer",
        "layer": {"config": {"name": "full"}, "corpus": used},
        "items_file_hashes": {},
        "temperature": 0.0,
        "max_tokens": 1024,
        "context_tokens": 8192,
        "counts": counts,
        "started_at": "2026-12-29T00:00:00Z",
    }
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return folder


def publish(tmp_path: Path, corpus_dir: Path) -> tuple[int, str]:
    result = cli.invoke(
        app,
        ["runs", "publish", "r1", "--runs-dir", str(tmp_path / "runs"),
         "--out", str(tmp_path / "results"), "--corpus-dir", str(corpus_dir)],
    )  # fmt: skip
    return result.exit_code, result.output


def test_publish_copies_a_run_without_the_copied_text(tmp_path: Path, corpus_dir: Path) -> None:
    folder = scored_run(tmp_path, corpus_dir)
    code, out = publish(tmp_path, corpus_dir)
    assert code == 0 and "removed: sumber-0002" in out, out
    target = tmp_path / "results" / "r1"
    for name in ("manifest.json", "scores.jsonl", "log.txt"):
        assert (target / name).read_bytes() == (folder / name).read_bytes()
    first, second = read_generations(target / "generations.jsonl")
    assert first.output_text == "Jawaban [1]."
    assert second.output_text == f"Jawaban [1]. {note('dok#001')}"
    assert "kata60" in (folder / "generations.jsonl").read_text("utf-8"), "the run itself changed"
    code, out = publish(tmp_path, corpus_dir)
    assert code == 1 and "already exists" in out


def test_a_run_without_documents_needs_no_corpus(tmp_path: Path, corpus_dir: Path) -> None:
    folder = scored_run(tmp_path, corpus_dir, corpus=False)
    code, out = publish(tmp_path, tmp_path / "nowhere")
    assert code == 0, out
    copy = tmp_path / "results" / "r1" / "generations.jsonl"
    assert copy.read_bytes() == (folder / "generations.jsonl").read_bytes()


def test_the_run_must_be_checked_against_its_own_documents(
    tmp_path: Path, corpus_dir: Path
) -> None:
    scored_run(tmp_path, corpus_dir)
    code, out = publish(tmp_path, tmp_path / "nowhere")
    assert code == 1 and "does not exist" in out
    with (corpus_dir / "chunks.jsonl").open("a", encoding="utf-8") as handle:
        handle.write("\n")
    code, out = publish(tmp_path, corpus_dir)
    assert code == 1 and "other documents" in out
    assert not (tmp_path / "results").exists()


def test_only_scored_runs_are_published(tmp_path: Path, corpus_dir: Path) -> None:
    (scored_run(tmp_path, corpus_dir) / "scores.jsonl").unlink()
    code, out = publish(tmp_path, corpus_dir)
    assert code == 1 and "no scores.jsonl" in out
