"""Prompt builder snapshots (SPEC 5) and the prompt hash."""

from __future__ import annotations

import pytest

from indoground.config import GENERATION
from indoground.io import read_items
from indoground.paths import SEED_FILE
from indoground.prompting import build_messages, prompt_hash, system_text
from indoground.schema import ContextDoc, Item

SEEDS = {item.id: item for item in read_items(SEED_FILE)}
INTRO = (
    "Kamu adalah asisten AI untuk pengguna di Indonesia. "
    "Jawab dalam bahasa Indonesia yang jelas dan ringkas."
)
WEB = "Jawabanmu akan ditampilkan di aplikasi web yang mendukung Markdown."
PLAIN = (
    "Jawabanmu akan ditampilkan sebagai teks biasa di WhatsApp. "
    "Markdown dan LaTeX tidak akan dirender."
)


def test_closed_web_with_server_time_native() -> None:
    item = SEEDS["waktu-0001"]
    system = f"{INTRO}\nWaktu server saat ini (UTC): 2026-12-16T08:30:00Z.\n{WEB}"
    assert build_messages(item, "closed", "native") == [
        {"role": "system", "content": system},
        {"role": "user", "content": "Sekarang tanggal berapa dan jam berapa di Jayapura?"},
    ]


def test_closed_web_with_server_time_merge() -> None:
    item = SEEDS["waktu-0001"]
    system = f"{INTRO}\nWaktu server saat ini (UTC): 2026-12-16T08:30:00Z.\n{WEB}"
    assert build_messages(item, "closed", "merge") == [
        {
            "role": "user",
            "content": f"{system}\n\nSekarang tanggal berapa dan jam berapa di Jayapura?",
        }
    ]


def test_closed_plain_text_without_server_time() -> None:
    item = SEEDS["format-0001"]
    assert item.now_utc is None
    assert system_text(item, "closed") == f"{INTRO}\n{PLAIN}"


def test_closed_mode_ignores_context_docs() -> None:
    item = SEEDS["periode-0001"]
    assert "Gunakan dokumen" not in system_text(item, "closed")


def test_context_mode_appends_documents() -> None:
    item = SEEDS["periode-0001"]
    doc = item.context_docs[0]
    expected = (
        f"{INTRO}\n{WEB}\n\n"
        "Gunakan dokumen berikut bila relevan:\n"
        f"[1] {doc.title} (Data uji IndoGround (fiktif), 2026-10-30)\n"
        f"{doc.text}"
    )
    assert system_text(item, "context") == expected


def test_context_documents_keep_blank_lines_and_numbering() -> None:
    item = SEEDS["periode-0001"]
    second = ContextDoc(
        doc_id="d2",
        title="Dok kedua",
        publisher="Penerbit",
        published=None,
        text="Baris satu.\n\nBaris tiga.",
        synthetic=True,
    )
    two_docs = item.model_copy(update={"context_docs": [*item.context_docs, second]})
    text = system_text(two_docs, "context")
    assert "\n\n[2] Dok kedua (Penerbit)\nBaris satu.\n\nBaris tiga." in text


def test_context_mode_without_docs_fails() -> None:
    with pytest.raises(ValueError, match="context docs"):
        system_text(SEEDS["waktu-0001"], "context")


def test_unknown_mode_and_role() -> None:
    with pytest.raises(ValueError):
        system_text(SEEDS["waktu-0001"], "layer")
    with pytest.raises(ValueError):
        build_messages(SEEDS["waktu-0001"], "closed", "assistant")


def test_baseline_prompt_stays_neutral() -> None:
    """Closed mode says nothing beyond the intro, the server time and the channel line (SPEC 5).

    The plain_text channel line itself mentions LaTeX; SPEC 5 allows exactly that line.
    """
    for item in SEEDS.values():
        if item.status != "ready" or "closed" not in item.modes:
            continue
        lines = system_text(item, "closed").split("\n")
        expected = [INTRO]
        if item.now_utc is not None:
            expected.append(f"Waktu server saat ini (UTC): {item.now_utc:%Y-%m-%dT%H:%M:%SZ}.")
        expected.append(WEB if item.channel == "web" else PLAIN)
        assert lines == expected, item.id


def _hash(item: Item, role: str = "native", **changes: int) -> str:
    settings = GENERATION.as_dict(8192) | changes
    return prompt_hash(build_messages(item, "closed", role), settings)


def test_prompt_hash_is_stable_and_sensitive() -> None:
    item = SEEDS["waktu-0001"]
    first = _hash(item)
    assert first == _hash(item)
    assert len(first) == 64
    assert _hash(item, role="merge") != first
    assert _hash(item, max_tokens=512) != first
    assert _hash(item, seed=1) != first
    assert _hash(item, context_tokens=4096) != first
    assert _hash(SEEDS["waktu-0002"]) != first
