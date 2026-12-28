"""Recompute every generated and ready seed gold value without the generators' helpers.

Inputs are read back from the question or context-doc text, so these tests also catch an item
whose wording does not match its gold. Time zones come from the IANA database (zoneinfo), not
from the offsets the generators use; places are looked up in the reference CSVs with `csv`.
"""

from __future__ import annotations

import csv
import datetime as dt
import math
import re
from collections import Counter
from fractions import Fraction
from zoneinfo import ZoneInfo

import pytest

from indoground.gen import GENERATORS
from indoground.io import item_to_dict, read_items
from indoground.itemstore import load_all
from indoground.paths import ITEMS_DIR, REFERENCE_DIR, SEED_FILE
from indoground.schema import Item

IANA = {"WIB": "Asia/Jakarta", "WITA": "Asia/Makassar", "WIT": "Asia/Jayapura"}
GENERATED = {name: generate() for name, (_, generate) in GENERATORS.items()}
READY_SEEDS = [item for item in read_items(SEED_FILE) if item.status == "ready"]


def _by_category(category: str) -> list[Item]:
    generated = [item for items in GENERATED.values() for item in items]
    return [item for item in [*generated, *READY_SEEDS] if item.category == category]


# --- Places from the reference CSVs ---------------------------------------------------------


def _place_table() -> dict[str, tuple[str, str]]:
    """Every city, province and alias -> (province, zone)."""
    table: dict[str, tuple[str, str]] = {}
    with (REFERENCE_DIR / "zones_by_province.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            for name in [row["province"], *filter(None, row["aliases"].split("|"))]:
                table[name] = (row["province"], row["zone"])
    with (REFERENCE_DIR / "cities.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            for name in [row["city"], *filter(None, row["aliases"].split("|"))]:
                table[name] = (row["province"], row["zone"])
    return table


PLACES = _place_table()


def places_in(text: str) -> list[str]:
    """Place names in `text`, longest match first, without overlaps."""
    taken: list[tuple[int, int]] = []
    found: list[str] = []
    for name in sorted(PLACES, key=len, reverse=True):
        for match in re.finditer(rf"\b{re.escape(name)}\b", text):
            span = match.span()
            if any(span[0] < end and start < span[1] for start, end in taken):
                continue
            taken.append(span)
            found.append(name)
    return found


# --- waktu ----------------------------------------------------------------------------------

WAKTU = _by_category("waktu")


@pytest.mark.parametrize("item", WAKTU, ids=lambda item: item.id)
def test_waktu_gold(item: Item) -> None:
    gold = item.gold
    if gold.type == "local_datetime":
        (place,) = places_in(item.question)
        zone = PLACES[place][1]
        assert item.now_utc is not None
        local = item.now_utc.astimezone(ZoneInfo(IANA[zone]))
        assert gold.zone == zone
        assert gold.time == local.strftime("%H:%M")
        if gold.date is not None:
            assert gold.date == local.date()
    else:
        assert gold.type == "time_conversion"
        match = re.search(r"\b(\d{2})\.(\d{2}) (WIB|WITA|WIT)\b", item.question)
        assert match, "question must state the source time and zone"
        hours, minutes, source_zone = int(match[1]), int(match[2]), match[3]
        start = dt.datetime(2026, 12, 16, hours, minutes, tzinfo=ZoneInfo(IANA[source_zone]))
        mentioned = places_in(item.question)
        assert gold.targets
        for target in gold.targets:
            names = [n for n in mentioned if PLACES[n] == PLACES[target.place]]
            assert names, f"{target.place} is not named in the question"
            zone = PLACES[target.place][1]
            assert target.zone == zone
            assert target.time == start.astimezone(ZoneInfo(IANA[zone])).strftime("%H:%M")


def test_waktu_coverage() -> None:
    generated = GENERATED["waktu"]
    assert len(generated) == 35
    tags = Counter(tag for item in generated for tag in item.tags)
    assert tags["day_rollover"] >= 3
    assert tags["year_rollover"] >= 3
    assert tags["ikn"] >= 2
    provinces = {PLACES[name][0] for item in generated for name in places_in(item.question)}
    assert {"Kalimantan Barat", "Kalimantan Tengah"} <= provinces
    papua = {
        "Papua",
        "Papua Barat",
        "Papua Barat Daya",
        "Papua Selatan",
        "Papua Tengah",
        "Papua Pegunungan",
    }
    assert papua <= provinces
    registers = Counter(
        t for item in generated for t in item.tags if t in ("formal", "casual", "slang")
    )
    assert set(registers) == {"formal", "casual", "slang"}
    assert sum(registers.values()) == len(generated)


# --- format ---------------------------------------------------------------------------------

FORMAT = _by_category("format")
# Seed items predate the kind tags; their kind is stated here.
SEED_FORMAT_KINDS = {"format-0001": "quadratic", "format-0002": "discount", "format-0003": "circle"}
KINDS = {
    "quadratic",
    "discount",
    "increase",
    "percent_change",
    "double_discount",
    "percent_of",
    "remainder",
    "rectangle",
    "triangle",
    "circle",
    "cube",
    "cuboid",
    "cylinder",
    "trapezoid",
    "simple_interest",
}
TOKEN = re.compile(
    r"Rp(?P<money>\d{1,3}(?:\.\d{3})*)|(?P<pct>\d+(?:,\d+)?)\s?%|(?P<plain>\d+(?:,\d+)?)"
)
QUADRATIC = re.compile(r"(\d*)x²(?:\s*([+−-])\s*(\d*)x(?!\w))?(?:\s*([+−-])\s*(\d+))?\s*=\s*0")


def numbers(question: str) -> dict[str, list[Fraction]]:
    found: dict[str, list[Fraction]] = {"money": [], "pct": [], "plain": []}
    for match in TOKEN.finditer(question):
        kind = match.lastgroup
        assert kind is not None
        text = match[kind].replace(".", "") if kind == "money" else match[kind]
        found[kind].append(Fraction(text.replace(",", ".")))
    return found


def solve_quadratic(question: str) -> list[float]:
    match = QUADRATIC.search(question)
    assert match, "no quadratic equation in the question"

    def coefficient(sign: str | None, digits: str | None, default: int) -> int:
        value = int(digits) if digits else default
        return -value if sign in ("−", "-") else value

    a = coefficient(None, match[1], 1)
    b = coefficient(match[2], match[3], 1) if match[2] else 0
    c = coefficient(match[4], match[5], 0) if match[4] else 0
    root = math.sqrt(b * b - 4 * a * c)
    return sorted({(-b - root) / (2 * a), (-b + root) / (2 * a)})


def expected_number(kind: str, question: str, tags: list[str]) -> tuple[Fraction, str]:
    n = numbers(question)
    money, pct, plain = n["money"], n["pct"], n["plain"]
    pi = Fraction(22, 7)
    if kind in ("circle", "cylinder"):
        assert plain[-2:] == [22, 7], "π = 22/7 must be stated"
    if kind == "discount":
        return money[0] * (100 - pct[0]) / 100, "IDR"
    if kind == "increase":
        return money[0] * (100 + pct[0]) / 100, "IDR"
    if kind == "remainder":
        return money[0] * (100 - pct[0]) / 100, "IDR"
    if kind == "double_discount":
        return money[0] * (100 - pct[0]) * (100 - pct[1]) / 10_000, "IDR"
    if kind == "percent_change":
        return abs(money[1] - money[0]) / money[0] * 100, "percent"
    if kind == "percent_of":
        return plain[1] / plain[0] * 100, "percent"
    if kind == "rectangle":
        return plain[0] * plain[1], "m2" if "m²" in question else "cm2"
    if kind == "triangle":
        return plain[0] * plain[1] / 2, "cm2"
    if kind == "circle":
        return pi * plain[0] ** 2, "cm2"
    if kind == "cube":
        return plain[0] ** 3, "cm3"
    if kind == "cuboid":
        return plain[0] * plain[1] * plain[2], "cm3"
    if kind == "cylinder":
        return pi * plain[0] ** 2 * plain[1], "cm3"
    if kind == "trapezoid":
        return (plain[0] + plain[1]) / 2 * plain[2], "cm2"
    if kind == "simple_interest":
        principal, rate, duration = money[0], pct[0], plain[0]
        monthly_rate = "per bulan" in question
        unit = re.findall(r"\b\d+ (tahun|bulan)\b", question)[-1]
        periods = duration if monthly_rate == (unit == "bulan") else duration / 12
        assert not (monthly_rate and unit == "tahun"), "unsupported combination"
        interest = principal * rate / 100 * periods
        return (principal + interest if "si_total" in tags else interest), "IDR"
    raise AssertionError(f"no formula for {kind}")


def _kind(item: Item) -> str:
    if item.id in SEED_FORMAT_KINDS:
        return SEED_FORMAT_KINDS[item.id]
    kinds = [tag for tag in item.tags if tag in KINDS]
    assert len(kinds) == 1, f"expected one kind tag, got {kinds}"
    return kinds[0]


@pytest.mark.parametrize("item", FORMAT, ids=lambda item: item.id)
def test_format_gold(item: Item) -> None:
    kind = _kind(item)
    assert item.channel == "plain_text"
    if kind == "quadratic":
        assert item.gold.type == "math_solutions"
        assert sorted(item.gold.values) == pytest.approx(solve_quadratic(item.question), abs=1e-9)
        return
    assert item.gold.type == "number"
    value, unit = expected_number(kind, item.question, item.tags)
    assert item.gold.unit == unit
    assert item.gold.value == pytest.approx(float(value), rel=1e-12)
    for distractor in item.gold.distractors:
        assert distractor.value != pytest.approx(item.gold.value)


def test_format_coverage() -> None:
    generated = GENERATED["format"]
    assert len(generated) == 30
    kinds = Counter(_kind(item) for item in generated)
    assert kinds["quadratic"] == 8
    assert sum(1 for item in generated if "fractional_roots" in item.tags) == 3
    assert kinds["simple_interest"] == 6
    assert kinds["discount"] + kinds["double_discount"] + kinds["percent_change"] >= 4
    assert sum(kinds[k] for k in ("rectangle", "triangle", "circle", "trapezoid")) >= 4
    assert sum(kinds[k] for k in ("cube", "cuboid", "cylinder")) >= 3


# --- periode --------------------------------------------------------------------------------

PERIODE = _by_category("periode")
PHRASE = re.compile(r"(kuartal III|kuartal I|semester I|sembilan bulan pertama) (\d{4})")
PHRASE_CODES = {
    "kuartal I": "Q1",
    "semester I": "1H",
    "sembilan bulan pertama": "9M",
    "kuartal III": "Q3",
}
AMOUNT = re.compile(r"Rp(\d+(?:,\d+)?) (miliar|triliun)")
SCALE = {"miliar": 10**9, "triliun": 10**12}

# The seed documents list two figures per sentence, so their figures are transcribed here and
# checked against the text instead of parsed.
SEED_FIGURES = {
    "1H-2026": "Rp8,40 triliun",
    "9M-2026": "Rp13,05 triliun",
    "9M-2025": "Rp11,70 triliun",
    "Q3-2025": "Rp4,10 triliun",
}


def rupiah(text: str) -> Fraction:
    match = AMOUNT.fullmatch(text)
    assert match
    return Fraction(match[1].replace(",", ".")) * SCALE[match[2]]


def figures_from_doc(text: str) -> dict[str, Fraction]:
    figures: dict[str, Fraction] = {}
    for sentence in re.split(r"(?<=\.)\s+", text):
        amounts = AMOUNT.findall(sentence)
        if not amounts:
            continue
        phrases = PHRASE.findall(sentence)
        assert len(amounts) == 1 and len(phrases) == 1, sentence
        (number, scale), (phrase, year) = amounts[0], phrases[0]
        figures[f"{PHRASE_CODES[phrase]}-{year}"] = (
            Fraction(number.replace(",", ".")) * SCALE[scale]
        )
    return figures


def growth(new: Fraction, old: Fraction) -> float:
    return float((new / old - 1) * 100)


@pytest.mark.parametrize("item", PERIODE, ids=lambda item: item.id)
def test_periode_gold(item: Item) -> None:
    (doc,) = item.context_docs
    if item.provenance.generator == "indoground.gen.periode_synthetic":
        figures = figures_from_doc(doc.text)
        company = re.search(r"PT .+? Tbk \(fiktif\)", item.question)
        assert company and company[0] in doc.text
    else:
        for text in SEED_FIGURES.values():
            assert text in doc.text
        figures = {period: rupiah(text) for period, text in SEED_FIGURES.items()}

    q3 = figures["9M-2026"] - figures["1H-2026"]
    q3_last = figures.get("Q3-2025") or figures["9M-2025"] - figures["1H-2025"]
    gold = item.gold
    assert gold.type == "number"
    if gold.period == "Q3-2026":
        assert gold.unit == "IDR"
        assert gold.value == pytest.approx(float(q3), rel=1e-12)
        assert float(figures["9M-2026"]) in [d.value for d in gold.distractors]
    elif gold.period == "Q3-2026-YoY":
        assert gold.value == pytest.approx(growth(q3, q3_last), abs=1e-4)
    elif gold.period == "Q3-2026-QoQ":
        q2 = figures["1H-2026"] - figures["Q1-2026"]
        assert gold.value == pytest.approx(growth(q3, q2), abs=1e-4)
    elif gold.period == "9M-2026-YoY":
        assert gold.value == pytest.approx(growth(figures["9M-2026"], figures["9M-2025"]), abs=1e-4)
    else:
        raise AssertionError(f"unexpected period {gold.period}")
    for distractor in gold.distractors:
        assert distractor.value != pytest.approx(gold.value)


REAL = [
    item
    for item in read_items(ITEMS_DIR / "periode.jsonl")
    if item.provenance.method == "official_source" and item.status == "ready"
]
# Real companies: the published figures behind each answer, transcribed from the releases.
REAL_FIGURES = {
    "periode-0004": {"9M-2026": "Rp243.869 miliar", "1H-2026": "Rp157.913 miliar"},
    "periode-0005": {
        "9M-2026": "Rp243.869 miliar",
        "1H-2026": "Rp157.913 miliar",
        "Q1-2026": "Rp78.668 miliar",
    },
    "periode-0006": {"Q3-2026": "Rp5.555 miliar", "9M-2026": "Rp16.549 miliar"},
    "periode-0007": {"Q3-2026": "Rp5.555 miliar", "Q3-2025": "Rp4.736 miliar"},
    "periode-0008": {"9M-2026": "Rp113,5 triliun", "1H-2026": "Rp75,9 triliun"},
    "periode-0009": {"9M-2026-YoY": "3,5%", "1H-2026-YoY": "3,9%"},
    "periode-0010": {"9M-2026": "Rp45,2 triliun", "1H-2026": "Rp29,5 triliun"},
    "periode-0011": {"1H-2026": "Rp30,4 triliun", "Q1-2026": "Rp15,4 triliun"},
    "periode-0012": {
        "9M-2026": "Rp48,2 triliun",
        "1H-2026": "Rp31,2 triliun",
        "9M-2025": "Rp41,2 triliun",
    },
    "periode-0013": {"9M-2026": "Rp101,49 triliun", "1H-2026": "Rp65,53 triliun"},
}


def published(text: str) -> Fraction:
    """`Rp243.869 miliar` in rupiah, `3,5%` in percent."""
    match = re.fullmatch(r"(?:Rp)?([\d.]+(?:,\d+)?)(?: (miliar|triliun)|%)", text)
    assert match, text
    return Fraction(match[1].replace(".", "").replace(",", ".")) * SCALE.get(match[2], 1)


@pytest.mark.parametrize("item", REAL, ids=lambda item: item.id)
def test_periode_gold_real_companies(item: Item) -> None:
    texts = REAL_FIGURES[item.id]
    context = " ".join(doc.text for doc in item.context_docs)
    for text in texts.values():
        assert text in context, text
    source_urls = {source.url for source in item.provenance.sources}
    assert all(not doc.synthetic and doc.source_url in source_urls for doc in item.context_docs)

    f = {period: published(text) for period, text in texts.items()}
    gold = item.gold
    assert gold.type == "number" and gold.value is not None
    if gold.period in f:
        assert gold.value == float(f[gold.period])
    elif gold.period == "Q3-2026":
        assert gold.value == float(f["9M-2026"] - f["1H-2026"])
    elif gold.period == "Q2-2026":
        assert gold.value == float(f["1H-2026"] - f["Q1-2026"])
    elif gold.period == "Q3-2026-QoQ":
        q3, q2 = f["9M-2026"] - f["1H-2026"], f["1H-2026"] - f["Q1-2026"]
        assert gold.value == pytest.approx(growth(q3, q2), abs=1e-4)
    elif gold.period == "Q3-2026-YoY":
        assert gold.value == round(growth(f["Q3-2026"], f["Q3-2025"]))  # published without decimals
    else:
        raise AssertionError(f"unexpected period {gold.period}")

    assert gold.unit == ("percent" if gold.period.count("-") == 2 else "IDR")
    slack = gold.abs_tol if gold.abs_tol is not None else abs(gold.value) * (gold.rel_tol or 0)
    assert gold.distractors
    for distractor in gold.distractors:
        assert distractor.value is not None
        assert abs(distractor.value - gold.value) > 2 * slack, distractor.label
        if gold.unit == "IDR":
            assert distractor.value in [float(value) for value in f.values()], distractor.label


def test_every_real_periode_item_is_recomputed() -> None:
    assert {item.id for item in REAL} == set(REAL_FIGURES)


def test_periode_coverage() -> None:
    generated = GENERATED["periode"]
    assert len(generated) == 20
    periods = Counter(item.gold.period for item in generated)
    assert set(periods) == {"Q3-2026", "Q3-2026-YoY", "Q3-2026-QoQ"}
    tags = Counter(tag for item in generated for tag in item.tags)
    assert tags["scale_mix"] >= 1 and tags["decline"] >= 1
    for item in generated:
        assert item.provenance.method == "synthetic"
        assert all(doc.synthetic for doc in item.context_docs)
        assert item.question.count("(fiktif)") == 1
        labels = " ".join(d.label for d in item.gold.distractors)
        if item.gold.period == "Q3-2026":
            assert "9M-2026" in labels and "salah skala" in labels


# --- Committed data matches the generators --------------------------------------------------


def test_committed_generated_items_match_generators() -> None:
    """Generated gold is never hand-edited: data/items must equal a fresh `data generate`."""
    store = load_all(ITEMS_DIR)
    for module, generate in GENERATORS.values():
        on_disk = sorted(
            (
                item
                for items in store.values()
                for item in items
                if item.provenance.generator == module
            ),
            key=lambda item: item.id,
        )
        fresh = sorted(generate(), key=lambda item: item.id)
        assert [item_to_dict(i) for i in on_disk] == [item_to_dict(i) for i in fresh], (
            f"{module}: run `uv run indoground data generate`"
        )
