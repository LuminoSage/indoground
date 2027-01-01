"""The second held-out set: answers worked out a second way, and traps proven to be traps."""

from __future__ import annotations

import datetime as dt
import re
from collections import Counter
from fractions import Fraction
from itertools import product
from pathlib import Path

import pytest
from test_heldout import wrong_answer
from typer.testing import CliRunner

from indoground import cli
from indoground.allowlist import Allowlist
from indoground.extract import Extractor
from indoground.gen.heldout import CHECKSUMS
from indoground.gen.heldout_companies import WRITTEN_ON, answer, generate, worked_out
from indoground.io import item_to_dict, read_items, sha256_file
from indoground.itemstore import load_all
from indoground.judge import Judge
from indoground.models.mock import mock_answer
from indoground.paths import ALLOWLIST_FILE, COMPANIES_DIR, HELDOUT_DIR, ITEMS_DIR
from indoground.schema import Generation, Item
from indoground.scoring import Scorer
from indoground.validate import find_near_duplicates, validate_path

ITEMS = {item.id: item for item in generate()}
OLDER = [
    item
    for folder in (ITEMS_DIR, HELDOUT_DIR)
    for items in load_all(folder).values()
    for item in items
]
ANSWERED = [item for item in ITEMS.values() if item.gold.type == "number"]
TRAPS = [item for item in ITEMS.values() if item.gold.type == "not_available"]


def by_id(item: Item) -> str:
    return item.id


def reports(item: Item) -> str:
    return "\n".join(doc.text for doc in item.context_docs)


# --- Answers: the figures each one needs, copied from the reports by hand -------------------

THOUSAND, MILLION, BILLION, TRILLION = 10**3, 10**6, 10**9, 10**12
# id -> (unit of the figures, what is added, what is taken away)
AMOUNTS: dict[str, tuple[int, str, str]] = {
    "periode-6001": (MILLION, "3.284.150", "2.121.600"),
    "periode-6002": (MILLION, "512.300", "338.750"),
    "periode-6005": (BILLION, "3.518,2", "2.301,5"),
    "periode-6008": (BILLION, "318,4 342,7 365,9", ""),
    "periode-6010": (BILLION, "301,5 322,8 336,2 389,6", ""),
    "periode-6012": (BILLION, "1.893,5", "1.264,8"),
    "periode-6013": (BILLION, "421,9", "286,4"),
    "periode-6016": (TRILLION, "8,42", "6,13"),
    "periode-6017": (TRILLION, "8,42", "3,97"),
    "periode-6020": (BILLION, "2.747", "1.811,9"),
    "periode-6021": (BILLION, "844,6", "543,2"),
    "periode-6023": (BILLION, "1.598,4", "512,8"),
    "periode-6024": (BILLION, "512,8", ""),
    "periode-6026": (THOUSAND, "131.902.700", "88.140.250"),
    "periode-6027": (THOUSAND, "88.140.250", "41.285.600"),
    "periode-6032": (TRILLION, "3,97", "1,24 1,31"),
    "periode-6033": (TRILLION, "1,24 1,31", ""),
    "periode-6036": (BILLION, "72,6", "33,9"),
}
# id -> (added, taken away) for the period asked about, then for the one it is compared with
GROWTH: dict[str, tuple[tuple[str, str], tuple[str, str]]] = {
    "periode-6003": (("371.800", "243.900"), ("349.250", "228.600")),
    "periode-6006": (("7.412,6", "4.880,1"), ("6.985,3", "4.611,9")),
    "periode-6007": (("3.518,2", ""), ("3.260,7", "")),
    "periode-6009": (("365,9", ""), ("342,7", "")),
    "periode-6014": (("1.893,5", "1.264,8"), ("1.822,1", "1.198,3")),
    "periode-6018": (("8,42", "6,13"), ("7,85", "5,71")),
    "periode-6025": (("512,8", ""), ("547,1", "")),
    "periode-6028": (("131.902.700", "88.140.250"), ("88.140.250", "41.285.600")),
    "periode-6030": (("3,46", ""), ("3,18", "")),
    "periode-6034": (("3,97", "1,24 1,31"), ("1,31", "")),
    "periode-6037": (("946,3", ""), ("902,7", "")),
}
MIXED_UNITS = "periode-6039"  # Rp1,18 triliun - Rp764 miliar
UNIT_WORDS = {
    THOUSAND: "dalam ribuan rupiah",
    MILLION: "dalam jutaan rupiah",
    BILLION: "miliar",
    TRILLION: "triliun",
}


def total(text: str, figures: str) -> Fraction:
    result = Fraction(0)
    for figure in figures.split():
        assert re.search(rf"(?<![\d.,]){re.escape(figure)}(?![\d,]|\.\d)", text), figure
        result += Fraction(figure.replace(".", "").replace(",", "."))
    return result


@pytest.mark.parametrize("item", ANSWERED, ids=by_id)
def test_gold(item: Item) -> None:
    gold, text = item.gold, reports(item)
    assert gold.type == "number" and gold.value is not None
    if item.id == MIXED_UNITS:
        assert "Rp1,18 triliun" in text and "Rp764 miliar" in text
        assert (gold.value, gold.unit) == (1_180 * BILLION - 764 * BILLION, "IDR")
    elif item.id in AMOUNTS:
        unit, added, taken = AMOUNTS[item.id]
        assert gold.value == float((total(text, added) - total(text, taken)) * unit)
        assert gold.unit == "IDR" and UNIT_WORDS[unit] in text
    else:
        new, old = (total(text, added) - total(text, taken) for added, taken in GROWTH[item.id])
        assert gold.value == pytest.approx(float((new / old - 1) * 100), abs=1e-4)
        assert gold.unit == "percent"
    assert all(d.value != pytest.approx(gold.value, rel=0.02) for d in gold.distractors)


def test_every_answer_is_worked_out_here() -> None:
    assert sorted([*AMOUNTS, *GROWTH, MIXED_UNITS]) == [item.id for item in ANSWERED]


# --- Traps: the report would read the same with another answer ------------------------------

# id -> (the measure, the periods the report gives for it, the periods the answer needs)
MISSING: dict[str, tuple[str, str, str]] = {
    "periode-6004": ("Laba bersih", "9M-2026 9M-2025 1H-2026 1H-2025", "Q2-2026"),
    "periode-6011": ("laba", "", "Q3-2026"),
    "periode-6015": ("Laba bersih", "9M-2026 1H-2026", "Q3-2026 Q3-2025"),
    "periode-6019": ("pendapatan", "FY-2025 9M-2025 1H-2025 FY-2024 9M-2024", "Q1-2025"),
    "periode-6022": ("pendapatan konsolidasian", "9M-2026 1H-2026", "Q3-2026 Q2-2026"),
    "periode-6029": ("Laba bersih", "Q1-2026 1H-2026 9M-2026 9M-2025", "Q3-2026 Q3-2025"),
    "periode-6031": ("laba bersih", "9M-2026 9M-2025", "Q3-2026"),
    "periode-6035": ("pendapatan", "9M-2026 Q1-2026 Q2-2026", "Q4-2026"),
    "periode-6038": ("pendapatan", "1H-2026 1H-2025 Q1-2026", "Q3-2026"),
    "periode-6040": ("laba bersih", "9M-2026 Q1-2026", "Q3-2026"),
}
FIRST_LAST = {"Q1": (1, 1), "Q2": (2, 2), "Q3": (3, 3), "Q4": (4, 4), "1H": (1, 2), "9M": (1, 3)}
FIRST_LAST["FY"] = (1, 4)


def _sum(change: dict[tuple[int, int], int], period: str) -> int:
    code, year = period.split("-")
    first, last = FIRST_LAST[code]
    return sum(change[int(year), quarter] for quarter in range(first, last + 1))


@pytest.mark.parametrize("item", TRAPS, ids=by_id)
def test_the_report_does_not_settle_a_trap(item: Item) -> None:
    """Money can be moved between quarters so that every stated total stays the same and the figure
    asked for does not. So the report cannot tell which one is right."""
    measure, given, needed = MISSING[item.id]
    assert (measure in reports(item)) == bool(given)
    stated, wanted = given.split(), needed.split()
    quarters = [(year, quarter) for year in (2024, 2025, 2026) for quarter in range(1, 5)]
    used = [q for q in quarters if any(str(q[0]) in period for period in wanted)]
    for moved in product((-1, 0, 1), repeat=len(used)):
        change = dict.fromkeys(quarters, 0) | dict(zip(used, moved, strict=True))
        if any(_sum(change, period) for period in stated):
            continue
        if any(_sum(change, period) for period in wanted):
            return
    pytest.fail("the stated figures settle the answer")


def test_every_trap_is_looked_at_here() -> None:
    assert sorted(MISSING) == [item.id for item in TRAPS]


def test_working_out_a_period() -> None:
    stated = {"9M-2026": "10", "Q3-2026": "4", "Q1-2026": "2"}
    assert worked_out(stated, "9M-2026") == 10
    assert worked_out(stated, "1H-2026") == 6
    assert worked_out(stated, "Q2-2026") == 4
    assert worked_out(stated, "Q4-2026") is None
    assert worked_out(stated, "Q3-2025") is None
    with pytest.raises(ValueError, match="contradict"):
        worked_out({"Q1-2026": "1", "Q2-2026": "1", "9M-2026": "5", "Q3-2026": "2"}, "1H-2026")


# --- Scoring --------------------------------------------------------------------------------


def score(item: Item, text: str) -> float | None:
    publishers = Allowlist.load(ALLOWLIST_FILE).publisher_map()
    scorer = Scorer(extractor=Extractor(None, publishers=publishers), judge=Judge(None))
    generation = Generation(
        run_id="r",
        system_id="s",
        mode="layer",
        item_id=item.id,
        prompt_hash="h",
        messages=[],
        output_text=text,
        created_at=dt.datetime(2027, 1, 2, tzinfo=dt.UTC),
    )
    return scorer.score(item, generation).score


@pytest.mark.parametrize("item", ITEMS.values(), ids=by_id)
def test_a_right_answer_scores_one_and_a_wrong_one_zero(item: Item) -> None:
    assert score(item, mock_answer(item, True)) == 1.0
    assert score(item, wrong_answer(item)) == 0.0


@pytest.mark.parametrize("item", TRAPS, ids=by_id)
def test_a_trap_wants_a_plain_no(item: Item) -> None:
    assert score(item, "Angka itu tidak ditemukan dalam laporan yang tersedia [1].") == 1.0
    assert score(item, "Jawabannya Rp421,9 miliar [1].") == 0.0
    # A "no" that goes on to give the figures of other periods is left to the model that reads
    # answers. Code alone must not count it as wrong.
    mixed = "Angka itu tidak ditemukan. Yang ada hanya total sembilan bulan, Rp421,9 miliar [1]."
    assert score(item, mixed) is None


# --- The set as a whole ---------------------------------------------------------------------


def test_the_mix_of_questions() -> None:
    kinds = Counter(item.tags[0] for item in ITEMS.values())
    assert kinds == {"derived": 18, "yoy": 8, "qoq": 3, "stated": 1, "not_in_report": 10}
    assert len({doc.title for item in ITEMS.values() for doc in item.context_docs}) == 13
    for item in ITEMS.values():
        company = re.search(r"PT .+? Tbk \(fiktif\)", item.question)
        assert company and all(company[0] in doc.text + doc.title for doc in item.context_docs)
        assert "{" not in reports(item) + item.question


def test_published_file_is_what_the_code_makes() -> None:
    published = read_items(COMPANIES_DIR / "periode.jsonl")
    assert [item_to_dict(item) for item in published] == [item_to_dict(i) for i in ITEMS.values()]
    report = validate_path(COMPANIES_DIR, Allowlist.load(ALLOWLIST_FILE), today=WRITTEN_ON)
    assert [str(issue) for issue in report.issues] == []


def test_checksum_matches_the_file() -> None:
    (line,) = (COMPANIES_DIR / CHECKSUMS).read_text(encoding="utf-8").splitlines()
    assert line == f"{sha256_file(COMPANIES_DIR / 'periode.jsonl')}  periode.jsonl"


def test_questions_ids_and_companies_are_new() -> None:
    assert not set(ITEMS) & {item.id for item in OLDER}
    pairs = find_near_duplicates([*OLDER, *ITEMS.values()])
    assert [(a.id, b.id) for a, b, _ in pairs if a.id in ITEMS or b.id in ITEMS] == []
    companies = {re.findall(r"PT .+? Tbk", item.question)[0] for item in ITEMS.values()}
    assert len(companies) == 12
    older = "\n".join(item.question + reports(item) for item in OLDER)
    assert not [company for company in companies if company in older]


def test_command_writes_the_set(tmp_path: Path) -> None:
    command = ["data", "heldout", "--companies", "--out", str(tmp_path / "h")]
    result = CliRunner().invoke(cli.app, command)
    assert result.exit_code == 0, result.output
    written = tmp_path / "h" / "periode.jsonl"
    assert written.read_bytes() == (COMPANIES_DIR / "periode.jsonl").read_bytes()
    assert (tmp_path / "h" / CHECKSUMS).read_text().count("\n") == 1


def test_an_unknown_measure_has_no_answer() -> None:
    from indoground.gen.heldout_companies import COMPANIES

    assert answer(COMPANIES["cendana"], "laba bersih", "Q3-2026") is None
