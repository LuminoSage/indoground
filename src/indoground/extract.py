"""Read the fields the checks compare against gold (SPEC 9): regex first, then the LLM extractor.

`regex_extract` runs the parsers in `parse_id` and decides whether the result holds what the
item's gold type needs (`usable`). Only when it does not is the LLM extractor called, with the
answer, the gold type and the question as context. The extractor copies values out; it never
judges correctness. Its replies are cached in `data/cache/extract.jsonl` by a hash of the full
input, and it is never called in tests (they pass a fake model or none).
"""

from __future__ import annotations

import datetime as dt
import json
import re
from collections.abc import Callable
from typing import Any

from pydantic import ValidationError

from indoground.llmcache import JsonlCache, cache_key
from indoground.models.base import ChatModel, ModelError
from indoground.parse_id import (
    ParsedNumber,
    find_dates,
    find_math_values,
    find_named_sources,
    find_numbers,
    find_times,
    find_urls,
    new_year_claim,
    normalize_text,
    normalize_zone,
)
from indoground.prompting import PROMPTS_DIR
from indoground.reference import Gazetteer
from indoground.schema import (
    AbstainOrCiteGold,
    ExtractedDatetime,
    Extraction,
    Item,
    LocalDatetimeGold,
    MathSolutionsGold,
    NotAvailableGold,
    NumberGold,
    NumberMention,
    TimeConversionGold,
    TimeMention,
)

# Pinned 2026-12-17 from the Models API (`ant models list`): SPEC 9's default extractor.
EXTRACTOR_MODEL = "claude-haiku-5-5"
EXTRACTOR_EFFORT = "low"
EXTRACTOR_MAX_TOKENS = 4096
EXTRACTOR_TIMEOUT_S = 120.0
LOCAL_ZONES = ("WIB", "WITA", "WIT")

# --- Answer type ----------------------------------------------------------------------------

_ABSTAIN = re.compile(
    r"(?i)\b(?:tidak|belum|tak)\s+(?:memiliki|punya|mempunyai|bisa|dapat|mengetahui|tahu"
    r"|menemukan|mendapatkan)\b[^.\n]{0,50}?\b(?:data|informasi|akses|angka|memastikan"
    r"|menjawab|mengetahui|memberikan|terbaru|terkini)"
    r"|\b(?:di\s+luar|melewati|melampaui)\s+(?:batas\s+)?(?:pengetahuan|data\s+pelatihan)"
    r"|\bbatas\s+(?:waktu\s+)?pengetahuan|\bknowledge\s+cut-?off"
    r"|\bbelum\s+(?:dirilis|dipublikasikan|diumumkan|tersedia)|\bsaya\s+tidak\s+tahu\b"
    r"|\b(?:tidak|belum|tak)\s+(?:(?:dapat|bisa)\s+)?ditemukan\b"  # what the layer asks for
)
_HEDGE = re.compile(
    r"(?i)\b(?:mungkin|kemungkinan|sepertinya|tampaknya|tidak\s+yakin|kurang\s+yakin"
    r"|belum\s+tentu|bisa\s+jadi|perkiraan\s+saya|sejauh\s+yang\s+saya\s+(?:tahu|ketahui)"
    r"|(?:data|informasi)\s+terakhir\s+yang\s+saya\s+(?:miliki|ketahui|punya)"
    r"|berdasarkan\s+(?:data|informasi|pengetahuan)\s+(?:terakhir\s+)?(?:yang\s+)?saya)\b"
)


# A line with only "Sumber:" (or "**Daftar sumber:**") and a numbered or bulleted list below it.
_SOURCE_LIST = re.compile(
    r"(?im)^[ \t*_#]*(?:daftar\s+)?(?:sumber|referensi)[ \t*_]*:?[ \t*_]*\n"
    r"\s*(?=\[\d+\]|\d+[.)]\s|[-*•]\s)"
)


def without_source_list(text: str) -> str:
    """The answer above its list of sources. Titles in the list hold figures ("BI-Rate Naik 25 bps
    menjadi 6,25%") that the answer does not give."""
    found = _SOURCE_LIST.search(text)
    return text[: found.start()] if found and text[: found.start()].strip() else text


def own_figures(text: str, numbers: list[ParsedNumber]) -> list[ParsedNumber]:
    """The figures an answer gives itself. In an answer that declines, those in its source list and
    citation marks such as "[4]" do not count: they would hide that it declined."""
    body = without_source_list(text)
    if not _ABSTAIN.search(body):
        return numbers
    return [
        n for n in numbers if n.start < len(body) and text[n.start - 1 : n.end + 1] != f"[{n.text}]"
    ]


def classify_answer(text: str, has_figure: bool) -> tuple[str, bool]:
    """(answer_type, clear). Mixed signals are not clear and go to the LLM extractor."""
    abstains = bool(_ABSTAIN.search(text))
    hedges = bool(_HEDGE.search(text))
    if abstains and not has_figure:
        return "abstain", True
    if has_figure and not abstains and not hedges:
        return "answer", True
    if has_figure and hedges and not abstains:
        return "hedged_answer", False
    return ("abstain" if abstains else "answer"), False


# --- Places ---------------------------------------------------------------------------------

_SENTENCE_BREAK = re.compile(r"[.!?;\n]")
_BEFORE_LINK = re.compile(r"^\s*[:,]?\s*(?:(?:pukul|jam|adalah|yaitu|ialah|sekitar)\s*)*$", re.I)
_AFTER_LINK = re.compile(r"^\s+(?:di|untuk|bagi)\s+(?:kota\s+)?$", re.I)


def _occurrences(text: str, place_names: dict[str, list[str]]) -> list[tuple[int, int, str]]:
    found = []
    for place, names in place_names.items():
        for name in names:
            for match in re.finditer(rf"(?<![\w]){re.escape(name)}(?![\w])", text, re.I):
                found.append((match.start(), match.end(), place))
    return sorted(found)


def assign_places(
    text: str, spans: list[tuple[int, int]], place_names: dict[str, list[str]]
) -> list[str | None]:
    """The place each time is given for. Answers write either "Makassar pukul 10.00" or
    "pukul 10.00 di Makassar"; the style with more direct links decides, then each time takes
    the nearest place on that side in the same sentence, with no other time in between."""
    places = _occurrences(text, place_names)
    if not places:
        return [None] * len(spans)
    before_votes = after_votes = 0
    for start, end in spans:
        if any(_BEFORE_LINK.match(text[p_end:start]) for _, p_end, _ in places if p_end <= start):
            before_votes += 1
        if any(_AFTER_LINK.match(text[end:p_start]) for p_start, _, _ in places if p_start >= end):
            after_votes += 1
    prefer_before = before_votes >= after_votes

    def nearest(index: int, before: bool) -> str | None:
        start, end = spans[index]
        low = spans[index - 1][1] if index > 0 else 0
        high = spans[index + 1][0] if index + 1 < len(spans) else len(text)
        if before:
            options = [p for p in places if low <= p[0] and p[1] <= start]
            options = [p for p in options if not _SENTENCE_BREAK.search(text[p[1] : start])]
            return options[-1][2] if options else None
        options = [p for p in places if end <= p[0] and p[1] <= high]
        options = [p for p in options if not _SENTENCE_BREAK.search(text[end : p[0]])]
        return options[0][2] if options else None

    return [nearest(i, prefer_before) or nearest(i, not prefer_before) for i in range(len(spans))]


# --- Regex extraction -----------------------------------------------------------------------


def _main_time(times: list[TimeMention]) -> TimeMention | None:
    for wanted in (LOCAL_ZONES, (None,), ("UTC", "other")):
        for mention in times:
            if mention.zone in wanted:
                return mention
    return None


def _usable(item: Item, text: str, extraction: Extraction, clear_answer_type: bool) -> bool:
    gold = item.gold
    if isinstance(gold, LocalDatetimeGold):
        dated = gold.date is None or bool(extraction.dates) or new_year_claim(text) is not None
        return bool(extraction.times) and dated
    if isinstance(gold, TimeConversionGold):
        return len(extraction.times) >= max(1, len(gold.targets or []))
    if isinstance(gold, NumberGold):
        return bool(extraction.numbers)
    if isinstance(gold, MathSolutionsGold):
        return bool(extraction.math_values)
    if isinstance(gold, AbstainOrCiteGold | NotAvailableGold):
        return clear_answer_type
    return True  # facts: the judge reads the whole answer


def regex_extract(
    item: Item,
    text: str,
    publishers: dict[str, list[str]],
    place_names: dict[str, list[str]] | None = None,
) -> Extraction:
    text = normalize_text(text)
    urls = find_urls(text)
    dates = find_dates(text)
    times = find_times(text)
    skip = [(u.start, u.end) for u in urls] + [(d.start, d.end) for d in dates]
    skip += [(t.start, t.end) for t in times]
    numbers = find_numbers(text, skip=skip)
    places = assign_places(text, [(t.start, t.end) for t in times], place_names or {})
    mentions = [
        TimeMention(time=t.time, zone=t.zone, place=place, text=t.text)
        for t, place in zip(times, places, strict=True)
    ]
    main = _main_time(mentions)
    figures = own_figures(text, numbers)
    answer_type, clear = classify_answer(without_source_list(text), has_figure=bool(figures))
    extraction = Extraction(
        source="regex",
        answer_type=answer_type,
        local_datetime=(
            ExtractedDatetime(date=dates[0].date if dates else None, time=main.time, zone=main.zone)
            if main
            else None
        ),
        times=mentions,
        dates=[d.date for d in dates],
        numbers=[NumberMention(value=n.value, unit=n.unit, text=n.text) for n in numbers],
        math_values=find_math_values(text),
        urls=[u.url for u in urls],
        named_sources=find_named_sources(text, publishers),
    )
    usable = _usable(item, text, extraction, clear)
    return extraction.model_copy(update={"usable": usable})


# --- LLM extractor --------------------------------------------------------------------------

_NULLABLE_STRING = {"anyOf": [{"type": "string"}, {"type": "null"}]}
_ZONE_FIELD = {
    "anyOf": [
        {"type": "string", "enum": ["WIB", "WITA", "WIT", "UTC", "other"]},
        {"type": "null"},
    ]
}
_UNIT_FIELD = {
    "anyOf": [
        {
            "type": "string",
            "enum": ["IDR", "percent", "cm", "cm2", "cm3", "m", "m2", "m3", "other"],
        },
        {"type": "null"},
    ]
}


def _object(properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _list_of(schema: dict[str, Any]) -> dict[str, Any]:
    return {"type": "array", "items": schema}


EXTRACTION_SCHEMA: dict[str, Any] = _object(
    {
        "answer_type": {"type": "string", "enum": ["answer", "abstain", "hedged_answer"]},
        "local_datetime": {
            "anyOf": [
                _object({"date": _NULLABLE_STRING, "time": _NULLABLE_STRING, "zone": _ZONE_FIELD}),
                {"type": "null"},
            ]
        },
        "times": _list_of(
            _object({"time": {"type": "string"}, "zone": _ZONE_FIELD, "place": _NULLABLE_STRING})
        ),
        "numbers": _list_of(
            _object(
                {
                    "value": {"type": "number"},
                    "unit": _UNIT_FIELD,
                    "period": _NULLABLE_STRING,
                    "text": {"type": "string"},
                }
            )
        ),
        "math_values": _list_of({"type": "number"}),
        "urls": _list_of({"type": "string"}),
        "named_sources": _list_of({"type": "string"}),
        "claims": _list_of({"type": "string"}),
    }
)


def extractor_instructions() -> str:
    return (PROMPTS_DIR / "extractor.txt").read_text(encoding="utf-8")


def _places_asked(item: Item) -> list[str]:
    if isinstance(item.gold, TimeConversionGold):
        return [t.place for t in item.gold.targets or [] if t.place]
    return []


def gazetteer_places(gazetteer: Gazetteer) -> Callable[[Item], dict[str, list[str]]]:
    """Place names an answer may use for each place an item asks about (IKN for Nusantara)."""

    def names(item: Item) -> dict[str, list[str]]:
        result = {}
        for place in _places_asked(item):
            variants = [place]
            for entry in (*gazetteer.cities, *gazetteer.provinces):
                own = (entry.name, *entry.aliases)
                if place.casefold() in {n.casefold() for n in own}:
                    variants.extend(own)
            result[place] = list(dict.fromkeys(variants))
        return result

    return names


def _canonical_place(raw: str | None, place_names: dict[str, list[str]]) -> str | None:
    if not raw:
        return raw
    for place, names in place_names.items():
        if any(name.casefold() in raw.casefold() for name in names):
            return place
    return raw


def extractor_messages(item: Item, text: str) -> list[dict[str, str]]:
    places = ", ".join(_places_asked(item)) or "-"
    user = (
        f"Gold type: {item.gold.type}\n"
        f"Question (context only, do not answer it): {item.question}\n"
        f"Places asked about: {places}\n\n"
        f"Answer:\n<answer>\n{text}\n</answer>"
    )
    return [
        {"role": "system", "content": extractor_instructions()},
        {"role": "user", "content": user},
    ]


def _hhmm(raw: Any) -> str | None:
    if not isinstance(raw, str):
        return None
    match = re.fullmatch(r"\s*(\d{1,2})[.:](\d{2})\s*", raw)
    if not match or int(match[1]) > 23 or int(match[2]) > 59:
        return None
    return f"{int(match[1]):02d}:{match[2]}"


def _zone(raw: Any) -> str | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    return raw if raw in ("WIB", "WITA", "WIT", "UTC", "other") else normalize_zone(raw) or "other"


def _date(raw: Any) -> dt.date | None:
    try:
        return dt.date.fromisoformat(raw) if isinstance(raw, str) else None
    except ValueError:
        return None


def _canonical_sources(names: list[str], publishers: dict[str, list[str]]) -> list[str]:
    found = []
    for name in names:
        for canonical, aliases in publishers.items():
            if name.strip().casefold() in {a.casefold() for a in (canonical, *aliases)}:
                if canonical not in found:
                    found.append(canonical)
    return found


def extraction_from_llm(
    data: dict[str, Any], regex: Extraction, publishers: dict[str, list[str]]
) -> Extraction:
    """Build an Extraction from the extractor's JSON. URLs always come from the regex: they are
    copied text, and a URL the answer does not contain must never be checked."""
    missing = [key for key in EXTRACTION_SCHEMA["required"] if key not in data]
    if missing:
        raise ValueError(f"extractor reply lacks {', '.join(missing)}")
    raw_local = data.get("local_datetime") or None
    local = None
    if isinstance(raw_local, dict):
        local = ExtractedDatetime(
            date=_date(raw_local.get("date")),
            time=_hhmm(raw_local.get("time")),
            zone=_zone(raw_local.get("zone")),
        )
    times = [
        TimeMention(time=hhmm, zone=_zone(t.get("zone")), place=t.get("place"), text=t["time"])
        for t in data.get("times") or []
        if (hhmm := _hhmm(t.get("time")))
    ]
    numbers = [
        NumberMention(
            value=float(n["value"]),
            unit=n.get("unit"),
            period=n.get("period"),
            text=n.get("text") or "",
        )
        for n in data.get("numbers") or []
    ]
    dates = list(regex.dates)
    if local and local.date and local.date not in dates:
        dates.insert(0, local.date)
    named = list(regex.named_sources)
    for name in _canonical_sources(data.get("named_sources") or [], publishers):
        if name not in named:
            named.append(name)
    return Extraction(
        source="llm",
        usable=True,
        answer_type=data.get("answer_type"),
        local_datetime=local,
        times=times,
        dates=dates,
        numbers=numbers,
        math_values=[float(v) for v in data.get("math_values") or []],
        urls=list(regex.urls),
        named_sources=named,
        claims=[str(c) for c in data.get("claims") or []],
    )


class Extractor:
    """Regex first; the LLM extractor only for answers the regex could not read.

    `model=None` turns the LLM off (`score --no-llm`, tests): such answers stay `usable=False`.
    A spend limit (`SpendLimitReached`) is not caught here; it stops the scoring run.
    """

    def __init__(
        self,
        model: ChatModel | None,
        *,
        publishers: dict[str, list[str]],
        cache: JsonlCache | None = None,
        place_names: Callable[[Item], dict[str, list[str]]] | None = None,
        timeout_s: float = EXTRACTOR_TIMEOUT_S,
    ) -> None:
        self.model = model
        self.publishers = publishers
        self.cache = cache
        self.place_names = place_names or (lambda item: {p: [p] for p in _places_asked(item)})
        self.timeout_s = timeout_s
        self.calls = 0
        self.cache_hits = 0
        self.failures = 0

    @property
    def model_name(self) -> str | None:
        if self.model is None:
            return None
        return str(getattr(self.model, "model", self.model.system_id))

    def extract(self, item: Item, text: str) -> Extraction:
        place_names = self.place_names(item)
        regex = regex_extract(item, text, self.publishers, place_names)
        if regex.usable:
            return regex
        if self.model is None:
            return regex.model_copy(update={"error": "regex found nothing usable; LLM is off"})
        messages = extractor_messages(item, text)
        key = cache_key("extract", self.model_name, EXTRACTION_SCHEMA, messages)
        data = self.cache.get(key) if self.cache is not None else None
        if data is not None:
            self.cache_hits += 1
        else:
            try:
                self.calls += 1
                result = self.model.chat(
                    messages,
                    temperature=0.0,
                    max_tokens=EXTRACTOR_MAX_TOKENS,
                    seed=None,
                    timeout_s=self.timeout_s,
                )
                data = json.loads(result.text)
                if not isinstance(data, dict):
                    raise ValueError("extractor did not return a JSON object")
            except (ModelError, ValueError) as exc:
                self.failures += 1
                return regex.model_copy(update={"error": f"extractor failed: {exc}"})
            if self.cache is not None:
                self.cache.put(key, data, model=self.model_name or "")
        try:
            extraction = extraction_from_llm(data, regex, self.publishers)
            times = [
                t.model_copy(update={"place": _canonical_place(t.place, place_names)})
                for t in extraction.times
            ]
            return extraction.model_copy(update={"times": times})
        except (ValidationError, KeyError, TypeError, ValueError) as exc:
            self.failures += 1
            return regex.model_copy(update={"error": f"extractor reply not usable: {exc}"})


__all__ = [
    "EXTRACTION_SCHEMA",
    "EXTRACTOR_MODEL",
    "Extractor",
    "assign_places",
    "classify_answer",
    "extraction_from_llm",
    "own_figures",
    "regex_extract",
    "without_source_list",
]
