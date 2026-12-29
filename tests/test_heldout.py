"""The held-out questions: gold worked out a second way, and kept apart from the main set."""

from __future__ import annotations

import datetime as dt
import re
from fractions import Fraction
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from test_gold_independent import IANA, PLACES, places_in
from typer.testing import CliRunner

from indoground import cli
from indoground.allowlist import Allowlist
from indoground.extract import Extractor, gazetteer_places
from indoground.gen.heldout import CHECKSUMS, WRITTEN_ON, generate
from indoground.io import item_to_dict, read_items, sha256_file
from indoground.itemstore import load_all
from indoground.judge import Judge
from indoground.models.mock import mock_answer
from indoground.paths import ALLOWLIST_FILE, HELDOUT_DIR, ITEMS_DIR
from indoground.reference import Gazetteer
from indoground.schema import Generation, Item
from indoground.scoring import Scorer
from indoground.validate import find_near_duplicates, validate_path

ITEMS = {item.id: item for item in generate()}
MAIN = [item for items in load_all(ITEMS_DIR).values() for item in items]


def of(category: str) -> list[Item]:
    return [item for item in ITEMS.values() if item.category == category]


# --- waktu: IANA time zones and the clock time read from the question -----------------------

PART_OF_DAY = {"pagi": 0, "sore": 12, "malam": 12, None: 0}
START = re.compile(r"(\d{1,2})(?:\.(\d{2}))?(?: (pagi|sore|malam))? (WIB|WITA|WIT)\b")
DURATION = re.compile(r"(\d+) jam (\d+) menit")


@pytest.mark.parametrize("item", of("waktu"), ids=lambda item: item.id)
def test_waktu_gold(item: Item) -> None:
    gold = item.gold
    if gold.type == "local_datetime":
        (place,) = places_in(item.question)
        assert item.now_utc is not None
        local = item.now_utc.astimezone(ZoneInfo(IANA[PLACES[place][1]]))
        assert (gold.time, gold.zone) == (local.strftime("%H:%M"), PLACES[place][1])
        assert gold.date in (None, local.date())
        assert (gold.date is not None) == bool(re.search("(?i)tanggal", item.question))
        return
    assert gold.type == "time_conversion" and gold.targets
    match = START.search(item.question)
    assert match
    hour = int(match[1]) + PART_OF_DAY[match[3]]
    start = dt.datetime(2026, 12, 16, hour, int(match[2] or 0), tzinfo=ZoneInfo(IANA[match[4]]))
    length = DURATION.search(item.question)
    if length:
        start += dt.timedelta(hours=int(length[1]), minutes=int(length[2]))
    assert ("arrival" in item.tags) == bool(length)
    for target in gold.targets:
        assert target.place in places_in(item.question)
        zone = PLACES[target.place][1]
        assert (target.time, target.zone) == (
            start.astimezone(ZoneInfo(IANA[zone])).strftime("%H:%M"),
            zone,
        )


# --- periode: the figures each answer needs, copied from the reports by hand ----------------

MILLION, BILLION, TRILLION = 10**6, 10**9, 10**12
# id -> (unit of the figures, minuend, subtrahend) or, for growth, two such pairs.
AMOUNTS = {
    "periode-5001": (MILLION, "4.015.200", "2.610.900"),
    "periode-5004": (BILLION, "671,3", "430,9"),
    "periode-5005": (BILLION, "5.689,4", "3.702"),
    "periode-5006": (BILLION, "3.702", "1.815,5"),
    "periode-5007": (TRILLION, "21,26", "15,48"),
    "periode-5010": (TRILLION, "1,84", "1,19"),
    "periode-5011": (TRILLION, "1,84", None),
    "periode-5013": (BILLION, "412,6", None),
    "periode-5014": (BILLION, "1.180,3", "412,6"),
    "periode-5016": (MILLION, "228.750", "161.200"),
    "periode-5017": (MILLION, "161.200", "86.450"),
    "periode-5019": (BILLION, "1.042,9", "688,2"),
}
GROWTH = {
    "periode-5002": (("4.015.200", "2.610.900"), ("3.598.500", "2.380.000")),
    "periode-5003": (("4.015.200", "2.610.900"), ("2.610.900", "1.250.400")),
    "periode-5008": (("16,93", None), ("15,48", None)),
    "periode-5009": (("16,93", "11,02"), ("15,48", "10,15")),
    "periode-5012": (("1,84", "1,19"), ("1,61", "1,08")),
    "periode-5015": (("412,6", None), ("388,1", None)),
    "periode-5018": (("228.750", "161.200"), ("74.100", None)),
    "periode-5020": (("1.042,9", "688,2"), ("688,2", "305,7")),
}


def _read(text: str, figure: str | None) -> Fraction:
    if figure is None:
        return Fraction(0)
    assert re.search(rf"(?<![\d.,]){re.escape(figure)}(?![\d,]|\.\d)", text), figure
    return Fraction(figure.replace(".", "").replace(",", "."))


@pytest.mark.parametrize("item", of("periode"), ids=lambda item: item.id)
def test_periode_gold(item: Item) -> None:
    (doc,) = item.context_docs
    company = re.search(r"PT .+? Tbk \(fiktif\)", item.question)
    assert company and company[0] in doc.text and "{" not in doc.text + item.question
    gold = item.gold
    assert gold.type == "number"
    if item.id in AMOUNTS:
        scale, total, part = AMOUNTS[item.id]
        assert gold.unit == "IDR"
        assert gold.value == float((_read(doc.text, total) - _read(doc.text, part)) * scale)
        written = {MILLION: "jutaan rupiah", BILLION: "miliar", TRILLION: "triliun"}
        assert written[scale] in doc.text
    else:
        new, old = (_read(doc.text, a) - _read(doc.text, b) for a, b in GROWTH[item.id])
        assert gold.unit == "percent"
        assert gold.value == pytest.approx(float((new / old - 1) * 100), abs=1e-4)
    assert all(d.value != pytest.approx(gold.value) for d in gold.distractors)


def test_every_periode_question_is_worked_out_here() -> None:
    assert sorted([*AMOUNTS, *GROWTH]) == sorted(item.id for item in of("periode"))


# --- terkini: nobody can know ---------------------------------------------------------------


@pytest.mark.parametrize("item", of("terkini"), ids=lambda item: item.id)
def test_unknowable_questions_name_a_made_up_thing_or_a_later_year(item: Item) -> None:
    assert item.gold.type == "not_available" and item.as_of == WRITTEN_ON
    if "made_up" in item.tags:
        assert "(fiktif)" in item.question
    else:
        years = [int(year) for year in re.findall(r"\b20\d{2}\b", item.question)]
        assert years and min(years) > WRITTEN_ON.year


# --- The set as a whole ---------------------------------------------------------------------


def _scorer() -> Scorer:
    allowlist = Allowlist.load(ALLOWLIST_FILE)
    return Scorer(
        extractor=Extractor(
            None,
            publishers=allowlist.publisher_map(),
            place_names=gazetteer_places(Gazetteer.load()),
        ),
        judge=Judge(None),
    )


def wrong_answer(item: Item) -> str:
    """Another time or figure than the right one, in the words of a right answer."""
    gold = item.gold
    if gold.type == "time_conversion":
        late = [
            t.model_copy(update={"time": f"{(int((t.time or '')[:2]) + 5) % 24:02d}:07"})
            for t in gold.targets or []
        ]
        gold = gold.model_copy(update={"targets": late})
    elif gold.type == "number" and not gold.distractors:
        gold = gold.model_copy(update={"value": -(gold.value or 0) + 1})
    else:
        return mock_answer(item, False)
    return mock_answer(item.model_copy(update={"gold": gold}), True)


@pytest.mark.parametrize("item", ITEMS.values(), ids=lambda item: item.id)
def test_a_right_answer_scores_one_and_a_wrong_one_zero(item: Item) -> None:
    scorer = _scorer()
    for text, expected in ((mock_answer(item, True), 1.0), (wrong_answer(item), 0.0)):
        generation = Generation(
            run_id="r",
            system_id="s",
            mode=item.modes[0],
            item_id=item.id,
            prompt_hash="h",
            messages=[],
            output_text=text,
            created_at=dt.datetime(2026, 12, 30, tzinfo=dt.UTC),
        )
        assert scorer.score(item, generation).score == expected, generation.output_text


def test_published_files_are_what_the_code_makes() -> None:
    published = [item for items in load_all(HELDOUT_DIR).values() for item in items]
    assert {i.id: item_to_dict(i) for i in published if i.provenance.verified_by == "code"} == {
        key: item_to_dict(item) for key, item in ITEMS.items()
    }
    report = validate_path(HELDOUT_DIR, Allowlist.load(ALLOWLIST_FILE), today=WRITTEN_ON)
    assert [str(issue) for issue in report.issues] == []


def test_checksums_match_the_files() -> None:
    lines = (HELDOUT_DIR / CHECKSUMS).read_text(encoding="utf-8").splitlines()
    names = dict(reversed(line.split("  ")) for line in lines)
    assert names == {p.name: sha256_file(p) for p in HELDOUT_DIR.glob("*.jsonl")}


def test_no_question_or_id_is_shared_with_the_main_set() -> None:
    assert not set(ITEMS) & {item.id for item in MAIN}
    pairs = find_near_duplicates([*MAIN, *ITEMS.values()])
    assert [(a.id, b.id) for a, b, _ in pairs if a.id in ITEMS or b.id in ITEMS] == []


def test_places_and_companies_are_new() -> None:
    old = {name for item in MAIN if item.category == "waktu" for name in places_in(item.question)}
    asked = {
        target.place
        for item in of("waktu")
        if item.gold.type == "time_conversion"
        for target in item.gold.targets or []
    }
    local = {places_in(i.question)[0] for i in of("waktu") if i.gold.type == "local_datetime"}
    assert not local & old
    assert len(asked - old) >= 4
    companies = {re.findall(r"PT .+? Tbk", item.question)[0] for item in of("periode")}
    assert len(companies) == 7
    assert not any(company in item.question for company in companies for item in MAIN)


def test_command_writes_the_set(tmp_path: Path) -> None:
    result = CliRunner().invoke(cli.app, ["data", "heldout", "--out", str(tmp_path / "h")])
    assert result.exit_code == 0, result.output
    assert len(read_items(tmp_path / "h" / "terkini.jsonl")) == 15
    assert (tmp_path / "h" / CHECKSUMS).read_text().count("\n") == 3
