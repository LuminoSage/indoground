"""Integrity rules: one failing fixture per rule, plus the real seed and generated data."""

from __future__ import annotations

import datetime as dt
import shutil
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from indoground.allowlist import Allowlist
from indoground.gen import GENERATORS
from indoground.io import read_items
from indoground.itemstore import import_seed, replace_generated
from indoground.parse_id import find_named_sources
from indoground.paths import ITEMS_DIR, SEED_FILE
from indoground.validate import jaccard, normalize_question, validate_path

FIXTURES = Path(__file__).parent / "fixtures" / "validate"
TODAY = dt.date(2026, 12, 16)

# Fixture file -> the exact set of rules it must trip (with --strict, today = TODAY).
FAILING = {
    "schema_bad_time.jsonl": {"schema"},
    "rule1_id_prefix.jsonl": {"rule1-id"},
    "rule1_id_duplicate.jsonl": {"rule1-id"},
    "rule2_ready_null_gold.jsonl": {"rule2-ready"},
    "rule2_unknown_check.jsonl": {"rule2-checks"},
    "rule2_unsupported_mode.jsonl": {"rule2-modes"},
    "rule3_source_not_allowlisted.jsonl": {"rule3-official-source"},
    "rule3_verified_by_code.jsonl": {"rule3-official-source"},
    "rule4_computed_not_code.jsonl": {"rule4-computed"},
    "rule5_synthetic_doc_not_marked.jsonl": {"rule5-synthetic"},
    "rule6_plain_text_without_no_latex.jsonl": {"rule6-plain-text-latex"},
    "rule7_near_duplicate.jsonl": {"rule7-near-duplicate"},
    "rule8_stale_draft.jsonl": {"rule8-stale-draft"},
    "rule8_draft_without_created_on.jsonl": {"rule8-stale-draft"},
    "category_gold_type.jsonl": {"category-gold-type"},
    "context_docs_missing.jsonl": {"context-docs"},
    "draft_todo_missing.jsonl": {"draft-todo"},
}


@pytest.fixture(scope="module")
def allowlist() -> Allowlist:
    return Allowlist.load()


def _rules(path: Path, allowlist: Allowlist, *, strict: bool = True) -> set[str]:
    report = validate_path(path, allowlist, strict=strict, today=TODAY)
    return {issue.rule for issue in report.issues}


def test_every_fixture_file_is_covered() -> None:
    on_disk = {path.name for path in FIXTURES.glob("*.jsonl")}
    assert on_disk == set(FAILING) | {"valid.jsonl"}


def test_valid_fixture_passes_strict(allowlist: Allowlist) -> None:
    assert _rules(FIXTURES / "valid.jsonl", allowlist) == set()


@pytest.mark.parametrize(("name", "expected"), sorted(FAILING.items()))
def test_failing_fixture_trips_exactly_its_rule(
    allowlist: Allowlist, name: str, expected: set[str]
) -> None:
    assert _rules(FIXTURES / name, allowlist) == expected


@pytest.mark.parametrize(
    "name", ["rule8_stale_draft.jsonl", "rule8_draft_without_created_on.jsonl"]
)
def test_stale_drafts_pass_without_strict(allowlist: Allowlist, name: str) -> None:
    assert _rules(FIXTURES / name, allowlist, strict=False) == set()


def test_issue_names_item_rule_and_line(allowlist: Allowlist) -> None:
    report = validate_path(FIXTURES / "rule4_computed_not_code.jsonl", allowlist, today=TODAY)
    (issue,) = report.issues
    assert issue.item_id == "waktu-0901"
    assert issue.location.endswith("rule4_computed_not_code.jsonl:1")
    assert "verified_by: code" in str(issue)


def test_item_in_wrong_category_file(tmp_path: Path, allowlist: Allowlist) -> None:
    misplaced = tmp_path / "format.jsonl"
    shutil.copy(FIXTURES / "rule4_computed_not_code.jsonl", misplaced)
    assert "file-category" in _rules(misplaced, allowlist)


def test_seed_file_passes(allowlist: Allowlist) -> None:
    assert _rules(SEED_FILE, allowlist, strict=False) == set()


def test_seeds_plus_generated_items_pass_strict(tmp_path: Path, allowlist: Allowlist) -> None:
    import_seed(SEED_FILE, tmp_path, today=TODAY)
    for module, generate in GENERATORS.values():
        replace_generated(tmp_path, module, generate())
    report = validate_path(tmp_path, allowlist, strict=True, today=TODAY)
    assert [str(issue) for issue in report.issues] == []
    assert len(report.items) == 13 + 35 + 30 + 20


@pytest.mark.parametrize(
    ("host", "allowed"),
    [
        ("bps.go.id", True),
        ("www.bmkg.go.id", True),
        ("idx.co.id", True),
        ("www.idx.co.id", True),
        ("ioh.co.id", True),
        ("go.id", False),
        ("notidx.co.id", False),
        ("ioh.co.id.example.com", False),
        ("kontan.co.id", False),
    ],
)
def test_allowlist_hosts(allowlist: Allowlist, host: str, allowed: bool) -> None:
    assert allowlist.allows_host(host) is allowed


def test_government_publishers_of_factual_items_can_be_cited_by_name(allowlist: Allowlist) -> None:
    publishers = allowlist.publisher_map()
    sources = {
        source.publisher
        for name in ("sumber", "terkini")
        for item in read_items(ITEMS_DIR / f"{name}.jsonl")
        if item.status == "ready"
        for source in item.provenance.sources
        if (urlsplit(source.url).hostname or "").endswith(".go.id")
    }
    assert len(sources) > 20
    unknown = [s for s in sources if not find_named_sources(f"Menurut {s}, angkanya.", publishers)]
    assert unknown == []


def test_publisher_names_are_unique(allowlist: Allowlist) -> None:
    aliases = [alias for names in allowlist.publisher_map().values() for alias in names]
    assert len(aliases) == len(set(aliases))


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Menurut Kementerian ESDM, harganya naik.", ["Kementerian ESDM"]),
        ("Setkab mencatat ada 38 provinsi.", ["Sekretariat Kabinet"]),
        ("Silakan cek situs resmi LPS.", ["LPS"]),
        ("Berdasarkan data Kementerian Investasi/BKPM tahun 2023", ["Kementerian Investasi"]),
        ("Dirilis oleh Kementerian Hukum dan HAM", ["Kementerian Hukum"]),
        # A mention is not a citation, also when it repeats the question.
        ("Tingkat Bunga Penjaminan LPS untuk simpanan rupiah belum saya ketahui.", []),
        ("Harga Referensi CPO ditetapkan Kementerian Perdagangan setiap bulan.", []),
        ("Pendapatan Telkom naik menurut Telkom.", []),
    ],
)
def test_publishers_cited_by_name(allowlist: Allowlist, text: str, expected: list[str]) -> None:
    assert find_named_sources(text, allowlist.publisher_map()) == expected


def test_normalize_and_jaccard() -> None:
    assert normalize_question("Jam  BERAPA, sekarang?") == "jam berapa sekarang"
    assert normalize_question("x² − 5x") == "x2 5x"
    assert jaccard({"a", "b"}, {"a", "b"}) == 1.0
    assert jaccard({"a", "b"}, {"b", "c"}) == pytest.approx(1 / 3)
