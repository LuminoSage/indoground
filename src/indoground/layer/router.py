"""Intent router: rules first, the model only when no rule applies (SPEC 11 step 1).

It reads the question and nothing else. The intents decide which tools run:

- `time_now`: what time or date it is somewhere.
- `time_convert`: a stated time in another place or zone.
- `finance`: a company figure for a report period.
- `math`: a calculation whose numbers are all in the question.
- `fact`: anything an official source would answer.
- `general`: none of these. Only the model fallback gives it.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Literal

from indoground.parse_id import find_dates, find_numbers, find_periods, find_times, normalize_text
from indoground.reference import Gazetteer

Intent = Literal["time_now", "time_convert", "finance", "math", "fact", "general"]
NEEDS_SOURCES: frozenset[Intent] = frozenset({"finance", "fact"})
PROMPT = Path(__file__).parent.parent / "prompts" / "router.txt"

_HOW_MANY = r"(?:berapa|brp|brapa)"
_NOW = re.compile(r"(?i)\b(?:sekarang|skrg|skrng|skg|saat\s+ini|kini|hari\s+ini|barusan)\b")
_CLOCK_QUESTION = re.compile(rf"(?i)\b(?:jam|pukul|pkl)\s+{_HOW_MANY}\b")
_DATE_QUESTION = re.compile(
    rf"(?i)\btanggal\s+{_HOW_MANY}\b|\bhari\s+apa\b|\b{_HOW_MANY}\s+tanggal\b"
    r"|\b(?:tanggal|jam|waktu)\b[^.?!]{0,30}\b(?:saat\s+ini|sekarang)\b"
)
_NEW_YEAR = re.compile(
    r"(?i)\b(?:masuk|memasuki|ganti|berganti|lewat)\s+tahun(?:\s+baru)?\b|\btahun\s*baruan\b"
)
_LOCAL_TIME = re.compile(r"(?i)\bwaktu\s+(?:setempat|sana|situ|lokal)\b")
# "Jam berapa bank buka di Medan?" asks for a schedule, not for the time.
_SCHEDULE = re.compile(
    r"(?i)\b(?:buka|tutup|berangkat|tiba|tayang|mulai|dimulai|berakhir|selesai|beroperasi"
    r"|jadwal|jadwalnya|kick\s?off)\b"
)
_METRIC = re.compile(
    r"(?i)\b(?:pendapatan|penjualan|omzet|omset|laba|rugi|ebitda|arus\s+kas|aset|utang|kredit"
    r"|dpk|margin|kinerja\s+keuangan|laporan\s+keuangan)(?:nya)?\b"
)
_COMPANY = re.compile(r"\b(?:PT|Tbk|Persero)\b|\([A-Z]{4}\)")
_GROWTH = re.compile(r"(?i)\b(?:yoy|qoq|year[- ]on[- ]year|quarter[- ]on[- ]quarter)\b")
_MATH_WORDS = re.compile(
    r"(?i)\b(?:persamaan|akar-akar|himpunan\s+penyelesaian|faktorkan|pertidaksamaan|luas|keliling"
    r"|volume|volumenya|jari-jari|diameter|bunga\s+tunggal|bunga\s+majemuk|hitunglah)\b"
    r"|[²³√π]|\^\d|\b\d*x\s*[-+=−]"
)
_FACT = re.compile(
    r"(?i)\b(?:sumber(?:nya)?|source(?:nya)?|menurut|resmi(?:nya)?|undang-undang|uu|pp|pmk"
    r"|permen\w*|peraturan|nomor|tarif|harga|inflasi|suku\s+bunga|bi-rate|ump|umk|apbn|jumlah"
    r"|penduduk|provinsi|presiden|menteri|gubernur|gempa|kapan|siapa|di\s+mana|dimana"
    r"|terbaru|terkini|terakhir|kemarin|tahun\s+(?:19|20)\d{2})\b|\b(?:19|20)\d{2}\b"
)
_YEAR = re.compile(r"(?:19|20)\d{2}")


@dataclass(frozen=True)
class Route:
    intents: tuple[Intent, ...]
    decided_by: Literal["rules", "model", "default"]

    def has(self, *wanted: Intent) -> bool:
        return any(intent in self.intents for intent in wanted)

    @property
    def needs_sources(self) -> bool:
        return any(intent in NEEDS_SOURCES for intent in self.intents)


def _asks_time(text: str) -> bool:
    return bool(_CLOCK_QUESTION.search(text) or _LOCAL_TIME.search(text))


def _operands(text: str) -> int:
    """Numbers to calculate with: not dates, clock times, years or periods."""
    skip = [(m.start, m.end) for m in (*find_dates(text), *find_times(text), *find_periods(text))]
    return sum(
        not (number.unit is None and _YEAR.fullmatch(number.text))
        for number in find_numbers(text, skip)
    )


def route_by_rules(question: str, gazetteer: Gazetteer) -> tuple[Intent, ...]:
    text = normalize_text(question)
    now, times = bool(_NOW.search(text)), find_times(text)
    places = gazetteer.find(text)
    if times and _asks_time(text):
        return ("time_convert",)
    if not times:
        clock = _CLOCK_QUESTION.search(text) and (now or (places and not _SCHEDULE.search(text)))
        date = _DATE_QUESTION.search(text) and now
        if clock or date or (_NEW_YEAR.search(text) and (now or _asks_time(text))):
            return ("time_now",)
    if _METRIC.search(text) and (
        find_periods(text) or _COMPANY.search(text) or _GROWTH.search(text)
    ):
        return ("finance",)
    if _MATH_WORDS.search(text) or _operands(text) >= 2:
        return ("math",)
    return ("fact",) if _FACT.search(text) else ()


@cache
def _instructions() -> str:
    return PROMPT.read_text(encoding="utf-8").strip()


_MODEL_WORDS: dict[str, Intent] = {
    "waktu": "time_now",
    "keuangan": "finance",
    "hitungan": "math",
    "fakta": "fact",
    "umum": "general",
}


def model_messages(question: str) -> list[dict[str, str]]:
    return [{"role": "user", "content": _instructions().format(question=question)}]


def read_model_answer(answer: str) -> Intent | None:
    """The one label in a short reply; None when it holds none or several."""
    words = set(re.findall(r"[a-z]+", answer.lower()[:80]))
    found = [intent for word, intent in _MODEL_WORDS.items() if word in words]
    return found[0] if len(found) == 1 else None


def route(
    question: str, gazetteer: Gazetteer, ask_model: Callable[[list[dict[str, str]]], str]
) -> Route:
    intents = route_by_rules(question, gazetteer)
    if intents:
        return Route(intents, "rules")
    intent = read_model_answer(ask_model(model_messages(question)))
    # An unreadable reply counts as a question of fact: searching costs little, inventing more.
    return Route((intent,), "model") if intent else Route(("fact",), "default")
