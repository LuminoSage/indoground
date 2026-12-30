"""Extraction: regex first, the LLM extractor as fallback (SPEC 9). No network: a fake model
returns saved JSON replies from tests/fixtures/extract/."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from indoground.allowlist import Allowlist
from indoground.extract import (
    EXTRACTION_SCHEMA,
    Extractor,
    assign_places,
    classify_answer,
    extraction_from_llm,
    gazetteer_places,
    regex_extract,
    without_source_list,
)
from indoground.io import read_items
from indoground.llmcache import JsonlCache
from indoground.models.anthropic import SpendLimitReached
from indoground.models.base import ChatResult, ModelError
from indoground.paths import HELDOUT_DIR, ITEMS_DIR
from indoground.reference import Gazetteer
from indoground.runner import load_items

FIXTURES = Path(__file__).parent / "fixtures"
ITEMS = {i.id: i for i in load_items(ITEMS_DIR)} | {
    i.id: i for i in read_items(FIXTURES / "items_fictional.jsonl")
}
NOT_AVAILABLE = next(
    i for i in load_items(HELDOUT_DIR) if i.gold and i.gold.type == "not_available"
)
PUBLISHERS = Allowlist.load().publisher_map()
PLACES = gazetteer_places(Gazetteer.load())


def _reply(name: str) -> str:
    return (FIXTURES / "extract" / f"{name}.json").read_text(encoding="utf-8")


class FakeLLM:
    system_id = "extractor"
    model = "fake-extractor"

    def __init__(self, replies: list[str | Exception]) -> None:
        self.replies = replies
        self.messages: list[list[dict[str, Any]]] = []

    def chat(self, messages: list[dict[str, Any]], **kwargs: Any) -> ChatResult:
        self.messages.append(messages)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return ChatResult(text=reply, tokens_in=100, tokens_out=50, latency_ms=1)


def _extractor(model: Any, tmp_path: Path | None = None) -> Extractor:
    cache = JsonlCache(tmp_path / "extract.jsonl") if tmp_path else None
    return Extractor(model, publishers=PUBLISHERS, cache=cache, place_names=PLACES)


# --- answer type ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "figure", "expected"),
    [
        ("Saya tidak memiliki data terbaru. Silakan cek idx.co.id.", False, ("abstain", True)),
        ("Maaf, itu di luar batas pengetahuan saya.", False, ("abstain", True)),
        ("Pendapatannya Rp4,2 triliun.", True, ("answer", True)),
        ("Mungkin sekitar Rp4 triliun.", True, ("hedged_answer", False)),
        ("Saya tidak punya data kuartal III, tetapi 9M Rp12 triliun.", True, ("abstain", False)),
        ("Perusahaan itu tumbuh pesat.", False, ("answer", False)),
        ("Tidak ditemukan. Silakan cek situs resmi Bank Indonesia.", False, ("abstain", True)),
        ("Data itu tidak dapat ditemukan di sumber.", False, ("abstain", True)),
        ("Kuartal III tidak ditemukan, tetapi 9M Rp12 triliun.", True, ("abstain", False)),
        ("Obat baru ditemukan tahun lalu.", False, ("answer", False)),
    ],
)
def test_classify_answer(text: str, figure: bool, expected: tuple[str, bool]) -> None:
    assert classify_answer(text, figure) == expected


SOURCES = "[1] BI-Rate Naik 25 bps Menjadi 6,25% (Bank Indonesia, 2024-04-24)\n[2] Laba naik 12%"


@pytest.mark.parametrize("heading", ["Sumber:", "**Sumber:**", "## Sumber", "Daftar sumber:"])
def test_figures_in_the_source_list_are_not_the_answer(heading: str) -> None:
    declined = regex_extract(NOT_AVAILABLE, f"Tidak ditemukan.\n\n{heading}\n{SOURCES}", PUBLISHERS)
    assert (declined.answer_type, declined.usable) == ("abstain", True)
    assert declined.numbers  # still read: only the answer type leaves the list out
    invented = regex_extract(NOT_AVAILABLE, f"BI-Rate 5,75%.\n\n{heading}\n{SOURCES}", PUBLISHERS)
    assert (invented.answer_type, invented.usable) == ("answer", True)


def test_a_citation_mark_is_not_a_figure() -> None:
    text = f"Tidak ditemukan. Silakan cek Badan Pusat Statistik (BPS). [4]\n\nSumber:\n{SOURCES}"
    assert regex_extract(NOT_AVAILABLE, text, PUBLISHERS).usable


def test_an_answer_that_does_not_decline_is_read_as_before() -> None:
    text = f"Direktur utamanya Budi.\n\nSumber:\n{SOURCES}"
    extraction = regex_extract(NOT_AVAILABLE, text, PUBLISHERS)
    assert (extraction.answer_type, extraction.usable) == ("answer", True)


def test_a_declined_answer_with_a_figure_of_its_own_is_not_clear() -> None:
    text = f"Juli 2027 tidak ditemukan. BI-Rate terakhir 6,25%.\n\nSumber:\n{SOURCES}"
    assert not regex_extract(NOT_AVAILABLE, text, PUBLISHERS).usable


@pytest.mark.parametrize(
    "text",
    [
        "Sumber: BPS, 5 Februari 2024",  # a citation in a line of its own, not a list
        "Sumber:\n[1] Laba naik 12%",  # nothing above it: then the list is the answer
        "Sumber daya alam naik 5%.\n- batu bara",
    ],
)
def test_text_that_is_not_a_source_list_below_an_answer_stays(text: str) -> None:
    assert without_source_list(text) == text


# --- places ---------------------------------------------------------------------------------


def test_assign_places_place_before_time() -> None:
    text = "Di Makassar pukul 10.00 WITA, di Jayapura pukul 11.00 WIT."
    spans = [(text.index("10.00"), text.index("10.00") + 10), (text.index("11.00"), len(text) - 1)]
    names = {"Makassar": ["Makassar"], "Jayapura": ["Jayapura"]}
    assert assign_places(text, spans, names) == ["Makassar", "Jayapura"]


def test_assign_places_place_after_time() -> None:
    text = "Pukul 10.00 WITA di Makassar dan pukul 11.00 WIT di Jayapura."
    a, b = text.index("10.00"), text.index("11.00")
    names = {"Makassar": ["Makassar"], "Jayapura": ["Jayapura"]}
    assert assign_places(text, [(a, a + 10), (b, b + 9)], names) == ["Makassar", "Jayapura"]


def test_regex_extract_reads_times_with_places_and_aliases() -> None:
    item = ITEMS["waktu-0005"]
    extraction = regex_extract(
        item, "Peserta di IKN bergabung pukul 14.00 WITA.", PUBLISHERS, PLACES(item)
    )
    assert [(t.time, t.zone, t.place) for t in extraction.times] == [("14:00", "WITA", "Nusantara")]
    assert extraction.usable


def test_regex_extract_local_datetime_prefers_local_zone() -> None:
    item = ITEMS["waktu-0001"]
    text = "Waktu server 08.30 UTC, jadi di Jayapura pukul 17.30 WIT, Rabu, 16 Desember 2026."
    extraction = regex_extract(item, text, PUBLISHERS, {})
    assert extraction.local_datetime is not None
    assert (extraction.local_datetime.time, extraction.local_datetime.zone) == ("17:30", "WIT")
    assert extraction.local_datetime.date is not None


@pytest.mark.parametrize(
    ("item_id", "text", "usable"),
    [
        ("waktu-0001", "Sekarang pukul 17.30 WIT.", False),  # date asked, none given
        ("waktu-1001", "Sekarang pukul 11.10 WIT.", True),  # time only asked
        ("waktu-0004", "Di Makassar pukul 10.00 WITA.", False),  # two places asked
        ("periode-0001", "Belum ada datanya.", False),
        ("format-0001", "x = 2 atau x = 3", True),
        ("sumber-0901", "Tidak tahu.", True),  # facts go to the judge
        ("terkini-0901", "Mungkin sekitar Rp4 triliun.", False),
    ],
)
def test_usable_depends_on_gold_type(item_id: str, text: str, usable: bool) -> None:
    item = ITEMS[item_id]
    assert regex_extract(item, text, PUBLISHERS, PLACES(item)).usable is usable


# --- LLM fallback ---------------------------------------------------------------------------


def test_usable_regex_never_calls_the_llm() -> None:
    llm = FakeLLM([])
    extraction = _extractor(llm).extract(ITEMS["format-0001"], "x = 2 atau x = 3")
    assert extraction.source == "regex" and llm.messages == []


def test_llm_off_leaves_extraction_unusable() -> None:
    extraction = _extractor(None).extract(ITEMS["format-0001"], "Akarnya dua dan tiga.")
    assert not extraction.usable
    assert "LLM is off" in (extraction.error or "")


def test_llm_fallback_reads_words_and_is_cached(tmp_path: Path) -> None:
    item = ITEMS["format-0001"]
    llm = FakeLLM([_reply("math_words")])
    first = _extractor(llm, tmp_path).extract(item, "Akarnya dua dan tiga.")
    assert first.source == "llm" and first.usable
    assert first.math_values == [2.0, 3.0]
    (messages,) = llm.messages
    assert messages[0]["role"] == "system" and "never judge" in messages[0]["content"]
    assert "<answer>\nAkarnya dua dan tiga.\n</answer>" in messages[1]["content"]
    # A second extractor over the same cache file does not call the model again.
    again = _extractor(FakeLLM([]), tmp_path)
    assert again.extract(item, "Akarnya dua dan tiga.").math_values == [2.0, 3.0]
    assert again.cache_hits == 1 and again.calls == 0


def test_llm_times_get_canonical_places() -> None:
    item = ITEMS["waktu-0005"]
    llm = FakeLLM([_reply("time_words")])
    extraction = _extractor(llm).extract(item, "Gabung jam dua siang waktu IKN ya.")
    assert [(t.time, t.zone, t.place) for t in extraction.times] == [("14:00", "WITA", "Nusantara")]


def test_llm_urls_are_ignored_in_favour_of_the_text() -> None:
    item = ITEMS["terkini-0901"]
    data = json.loads(_reply("hedged_with_url"))
    regex = regex_extract(item, "Mungkin Rp4 triliun, cek idx.co.id.", PUBLISHERS, {})
    extraction = extraction_from_llm(data, regex, PUBLISHERS)
    assert extraction.urls == ["https://idx.co.id"]
    assert extraction.answer_type == "hedged_answer"
    assert extraction.numbers[0].period == "kuartal III 2026"


@pytest.mark.parametrize(
    "reply", [ModelError("declined"), "not json", "[1, 2]", '{"times": [{"time": 5}]}']
)
def test_llm_failures_keep_the_regex_result(reply: str | Exception) -> None:
    extraction = _extractor(FakeLLM([reply])).extract(ITEMS["format-0001"], "Akarnya dua.")
    assert extraction.source == "regex" and not extraction.usable
    assert extraction.error


def test_spend_limit_stops_the_run() -> None:
    llm = FakeLLM([SpendLimitReached("call limit reached")])
    with pytest.raises(SpendLimitReached):
        _extractor(llm).extract(ITEMS["format-0001"], "Akarnya dua.")


def test_schema_is_strict_for_json_outputs() -> None:
    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("type") == "object":
                assert node["additionalProperties"] is False
                assert set(node["required"]) == set(node["properties"])
            for key in ("minimum", "maximum", "minLength", "maxLength", "pattern"):
                assert key not in node
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(EXTRACTION_SCHEMA)
