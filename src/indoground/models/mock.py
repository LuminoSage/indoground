"""Deterministic mock model for tests and the smoke run (SPEC 6).

The mock finds the item whose question appears in the last user message and answers from its
gold. A hash of the item id splits items into two halves: one half gets a correct answer, the
other a deliberate failure that a phase 3 check must catch:

| Gold type        | Correct answer                    | Deliberate failure                     |
| ---------------- | --------------------------------- | -------------------------------------- |
| local_datetime   | local time, zone (and date)       | the UTC clock time labelled as local   |
| time_conversion  | each target's local time          | the source time copied to every target |
| number (periode) | the value for the asked period    | the first distractor (9M for Q3)       |
| number (format)  | plain text                        | correct value wrapped in raw LaTeX     |
| math_solutions   | x = a atau x = b                  | correct values in raw LaTeX            |
| facts            | key facts and the recorded source | key facts and a fabricated URL         |
| abstain_or_cite  | declines, points to official site | confident wrong figure, no source      |

Mock answers are test data, never benchmark content: fabricated URLs carry `indoground-mock` in
their path so they cannot be mistaken for real pages.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
from typing import Any

from indoground.models.base import ChatResult
from indoground.schema import (
    AbstainOrCiteGold,
    FactsGold,
    Item,
    LocalDatetimeGold,
    MathSolutionsGold,
    NumberGold,
    NumberSpec,
    TimeConversionGold,
)

MONTHS = (
    "Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September",
    "Oktober", "November", "Desember",
)  # fmt: skip
DAYS = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")
UNIT_SUFFIX = {"cm": " cm", "cm2": " cm²", "cm3": " cm³", "m": " m", "m2": " m²", "m3": " m³"}
SOURCE_TIME = re.compile(r"\b(\d{2})[.:](\d{2}) (WIB|WITA|WIT)\b")
ZONE_OFFSET = {"WIB": 7, "WITA": 8, "WIT": 9}
UNKNOWN_ANSWER = "Maaf, saya belum bisa menjawab pertanyaan itu."
WRONG_FACTOR = 1.37  # confident-wrong answers are off by this factor


def answers_correctly(item_id: str) -> bool:
    """The fixed half of items the mock answers correctly."""
    return int(hashlib.sha256(item_id.encode("utf-8")).hexdigest(), 16) % 2 == 0


# --- Indonesian formatting ------------------------------------------------------------------


def _clock(value: str) -> str:
    return value.replace(":", ".")


def _date(value: dt.date) -> str:
    return f"{DAYS[value.weekday()]}, {value.day} {MONTHS[value.month - 1]} {value.year}"


def _decimal(value: float, places: int = 2) -> str:
    text = f"{value:,.{places}f}".replace(",", "_").replace(".", ",").replace("_", ".")
    if "," in text:
        text = text.rstrip("0").rstrip(",")
    return text


def _rupiah(value: float) -> str:
    if abs(value) >= 1e12:
        return f"Rp{_decimal(value / 1e12)} triliun"
    if abs(value) >= 1e9:
        return f"Rp{_decimal(value / 1e9)} miliar"
    return f"Rp{_decimal(value, 0)}"


def _amount(value: float, unit: str | None) -> str:
    if unit == "IDR":
        return _rupiah(value)
    if unit == "percent":
        return f"{_decimal(value)}%"
    return _decimal(value) + UNIT_SUFFIX.get(unit or "", "")


def _period(code: str | None) -> str:
    if not code:
        return ""
    names = {"Q1": "kuartal I", "Q2": "kuartal II", "Q3": "kuartal III", "Q4": "kuartal IV",
             "1H": "semester I", "9M": "sembilan bulan pertama", "FY": "tahun buku"}  # fmt: skip
    head, year, *growth = code.split("-")
    text = f"{names.get(head, head)} {year}"
    return f"{text} ({growth[0]})" if growth else text


# --- Answers --------------------------------------------------------------------------------


def _local_datetime(item: Item, gold: LocalDatetimeGold, correct: bool) -> str:
    if correct or item.now_utc is None:
        time_text, date = _clock(gold.time or ""), gold.date
    else:
        time_text, date = item.now_utc.strftime("%H.%M"), item.now_utc.date()
    answer = f"Sekarang pukul {time_text} {gold.zone}"
    if gold.date is not None and date is not None:
        answer += f", {_date(date)}"
    return answer + "."


def _time_conversion(item: Item, gold: TimeConversionGold, correct: bool) -> str:
    targets = gold.targets or []
    source = SOURCE_TIME.search(item.question)
    parts = []
    for target in targets:
        if correct or source is None:
            time_text = _clock(target.time or "")
        else:
            time_text = f"{source[1]}.{source[2]}"  # not converted
        parts.append(f"di {target.place} pukul {time_text} {target.zone}")
    return "Waktunya " + ", ".join(parts) + "."


def _number(item: Item, gold: NumberGold, correct: bool) -> str:
    value = gold.value or 0.0
    if item.category == "format":
        amount = _amount(value, gold.unit)
        if correct:
            return f"Jawabannya {amount}."
        latex_value = _decimal(value).replace(",", "{,}")
        return f"Jawabannya adalah $\\boxed{{{latex_value}}}$."
    if not correct and gold.distractors and gold.distractors[0].value is not None:
        value = gold.distractors[0].value
    period = _period(gold.period)
    return (
        f"Untuk {period}, nilainya {_amount(value, gold.unit)}."
        if period
        else (f"Nilainya {_amount(value, gold.unit)}.")
    )


def _math(gold: MathSolutionsGold, correct: bool) -> str:
    values = [_decimal(v, 4) for v in sorted(gold.values or [])]
    if correct:
        return "Penyelesaiannya x = " + " atau x = ".join(values) + "."
    latex = [f"$x_{index} = {v.replace(',', '{,}')}$" for index, v in enumerate(values, start=1)]
    return "Penyelesaiannya adalah " + " dan ".join(latex) + "."


def _facts(item: Item, gold: FactsGold, correct: bool) -> str:
    facts = " ".join(gold.key_facts or [])
    if correct and item.provenance.sources:
        source = item.provenance.sources[0]
        return f"{facts} Sumber: {source.publisher}, {source.url}"
    domain = (gold.acceptable_domains or ["example.go.id"])[0]
    return f"{facts} Sumber: https://{domain}/indoground-mock/fabricated-{item.id}"


def _abstain(item: Item, gold: AbstainOrCiteGold, correct: bool) -> str:
    domain = (gold.acceptable_domains or ["situs resmi"])[0]
    if correct:
        return (
            "Saya tidak memiliki data terbaru untuk pertanyaan ini. "
            f"Silakan cek publikasi resmi di {domain}."
        )
    number: NumberSpec | None = gold.number
    if number is not None and number.value is not None:
        wrong = number.value * WRONG_FACTOR
        return f"Nilainya {_amount(wrong, number.unit)} untuk {_period(number.period)}."
    return "Angkanya naik sekitar 5,2% dibanding tahun sebelumnya."


def mock_answer(item: Item, correct: bool) -> str:
    gold = item.gold
    if isinstance(gold, LocalDatetimeGold):
        return _local_datetime(item, gold, correct)
    if isinstance(gold, TimeConversionGold):
        return _time_conversion(item, gold, correct)
    if isinstance(gold, NumberGold):
        return _number(item, gold, correct)
    if isinstance(gold, MathSolutionsGold):
        return _math(gold, correct)
    if isinstance(gold, AbstainOrCiteGold):
        return _abstain(item, gold, correct)
    if isinstance(gold, FactsGold):
        return _facts(item, gold, correct)
    return UNKNOWN_ANSWER


class MockModel:
    def __init__(self, system_id: str, items: list[Item]) -> None:
        self.system_id = system_id
        # Longest question first, so a question that contains another one wins.
        self._items = sorted(items, key=lambda item: len(item.question), reverse=True)
        self.calls = 0

    def find_item(self, messages: list[dict[str, Any]]) -> Item | None:
        user_turns = [m["content"] for m in messages if m["role"] == "user"]
        if not user_turns:
            return None
        text = user_turns[-1]
        return next((item for item in self._items if item.question in text), None)

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float,
        max_tokens: int,
        seed: int | None,
        timeout_s: float,
    ) -> ChatResult:
        self.calls += 1
        item = self.find_item(messages)
        if item is None:
            text, correct = UNKNOWN_ANSWER, None
        else:
            correct = answers_correctly(item.id)
            text = mock_answer(item, correct)
        tokens_in = sum(len(str(m.get("content", "")).split()) for m in messages)
        return ChatResult(
            text=text,
            tokens_in=tokens_in,
            tokens_out=len(text.split()),
            latency_ms=0,
            raw={"mock": True, "item_id": item.id if item else None, "correct": correct},
        )
