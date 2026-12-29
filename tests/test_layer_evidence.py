"""Layer 0.2: figures looked up in whole documents, and corrected source numbers (SPEC 11)."""

from __future__ import annotations

import datetime as dt

import pytest
from layer_helpers import NLI_SETTINGS, StubNli

from indoground.layer.evidence import Evidence
from indoground.layer.number_words import find_number_words
from indoground.layer.passages import Passage
from indoground.layer.verifier import Decision, Verifier, drop_unsupported, with_marks


def source(number: int, text: str, page: str = "a", title: str = "Rilis") -> Passage:
    url = f"https://contoh.example/{page}"
    return Passage(number, f"{page}#{number:03d}", title, "Badan", url, dt.date(2030, 5, 1), text)


FEES = "Ketentuan iuran peserta mandiri diatur dalam peraturan baru."
AMOUNT = "Mulai 1 Juli 2030 iuran peserta mandiri kelas 1 menjadi Rp150.000 per orang per bulan."
MEDALS = (
    "Kontingen meraih 39 medali, yakni lima emas, 11 perak, dan 23 perunggu. "
    "Sebanyak 20 cabang olahraga diikuti."
)
DAYS = "Pemerintah menetapkan 18 hari libur nasional dan 8 hari cuti bersama tahun 2031."
OLD_DAYS = "Untuk tahun 2028, libur nasional dan cuti bersama berjumlah 27 hari."
TABLE = "Dinyatakan dalam jutaan Rupiah. Jumlah pendapatan 45,750,151 41,161,575 Total revenue"
LAW = "Tarif final sesuai PP 23 Tahun 2018 adalah 0,5% dari omzet, berlaku 7 tahun."


@pytest.mark.parametrize(
    ("text", "values"),
    [
        ("lima emas, 11 perak", [5]),
        ("dua puluh tiga perunggu", [23]),
        ("dua belas dan sebelas", [12, 11]),
        ("seratus dua belas medali", [112]),
        ("dua ratus sebelas", [211]),
        ("tiga ratus lima puluh ribu orang", [350_000]),
        ("dua juta lima ratus ribu rupiah", [2_500_000]),
        ("satu dua tiga", [1, 2, 3]),
        ("seribu dua ratus", [1200]),
        ("1,5 juta orang dan Rp 2 miliar", []),  # the digit parser reads these
        ("puluhan ribu orang", []),
    ],
)
def test_numbers_in_words(text: str, values: list[int]) -> None:
    found = find_number_words(text)
    assert [n.value for n in found] == values
    assert all(text[n.start : n.end] == n.text for n in found)


def test_units_of_numbers_in_words() -> None:
    assert [n.unit for n in find_number_words("sepuluh persen, dua ribu rupiah")] == [
        "percent",
        "IDR",
    ]


def marks(answer: str, *sources: Passage, cited: tuple[int, ...] = (1,)) -> tuple[int, ...] | None:
    """The source numbers the answer should have, or None when a figure is stated nowhere."""
    backing = Evidence(sources).back(answer, cited)
    return None if backing.unstated else backing.marks


def test_another_part_of_the_cited_document_counts() -> None:
    claim = "Iuran peserta mandiri kelas 1 adalah Rp150.000 [1]."
    assert marks(claim, source(1, FEES), source(2, AMOUNT)) == (2,)
    # The mark is right already: nothing moves.
    assert marks(claim, source(1, AMOUNT), source(2, FEES)) == (1,)
    # No part of the document says it.
    assert marks("Iurannya Rp160.000 [1].", source(1, FEES), source(2, AMOUNT)) is None


def test_a_document_that_was_not_cited_needs_a_sentence_about_the_same_thing() -> None:
    other = source(2, AMOUNT, "b")
    assert marks("Iuran peserta mandiri kelas 1 Rp150.000 [1].", source(1, FEES), other) == (1, 2)
    assert marks("Harga tiket kereta malam Rp150.000 [1].", source(1, FEES), other) is None


def test_figures_of_another_year_are_no_proof() -> None:
    both = source(1, DAYS), source(2, OLD_DAYS, "b")
    claim = "Libur nasional dan cuti bersama tahun {} ada 27 hari [1]."
    assert marks(claim.format(2031), *both) is None
    assert marks(claim.format(2028), *both) == (1, 2)


@pytest.mark.parametrize(
    ("answer", "ok"),
    [
        ("Indonesia meraih 5 medali emas [1].", True),  # written as "lima"
        ("Indonesia meraih 23 medali perunggu [1].", True),
        ("Indonesia meraih 20 medali emas [1].", False),  # 20 counts something else
        ("Jumlah medali perunggu Indonesia adalah 23 [1].", True),
        ("Jumlah medali perunggu Indonesia adalah 20 [1].", False),
        ("Indonesia meraih 6 medali emas [1].", False),
        ("Indonesia meraih 11 medali emas [1].", False),  # 11 perak, right after "lima emas,"
        ("Total 28 medali emas dan perunggu [1].", False),
    ],
)
def test_a_small_count_must_count_the_same_thing(answer: str, ok: bool) -> None:
    assert (marks(answer, source(1, MEDALS)) is not None) is ok


@pytest.mark.parametrize(
    ("answer", "ok"),
    [
        ("Total libur nasional dan cuti bersama tahun 2031 ada 26 hari [1].", True),  # 18 + 8
        ("Total libur nasional dan cuti bersama tahun 2031 ada 27 hari [1].", False),
        ("Libur nasional tahun 2031 berlangsung 26 minggu [1].", False),
    ],
)
def test_counts_of_one_thing_in_one_sentence_add_up(answer: str, ok: bool) -> None:
    assert (marks(answer, source(1, DAYS)) is not None) is ok


@pytest.mark.parametrize(
    ("answer", "ok"),
    [
        ("Pendapatan Rp45,75 triliun [1].", True),
        ("Pendapatan Rp45.750.151 juta [1].", True),
        ("Pendapatan Rp45,75 miliar [1].", False),
        ("Pendapatan Rp47,75 triliun [1].", False),
    ],
)
def test_a_table_in_millions(answer: str, ok: bool) -> None:
    assert (marks(answer, source(1, TABLE)) is not None) is ok


def test_the_title_is_part_of_the_source() -> None:
    page = source(1, "Bank sentral mengumumkan hasil rapat.", title="Suku Bunga Naik Menjadi 6,25%")
    assert marks("Suku bunga menjadi 6,25% [1].", page) == (1,)


def test_the_number_of_a_law_needs_its_year() -> None:
    assert marks("Menurut PP Nomor 23 Tahun 2018 tarifnya 0,5% [1].", source(1, LAW)) == (1,)
    assert marks("Menurut PP Nomor 7 Tahun 2018 tarifnya 0,5% [1].", source(1, LAW)) is None
    assert marks("Menurut PP Nomor 23 Tahun 2021 tarifnya 0,5% [1].", source(1, LAW)) is None


def test_part_of_a_date_is_not_a_count() -> None:
    page = source(1, "Peluncuran 7 pecahan uang kertas dilakukan pada hari ini (18/8) di Jakarta.")
    assert marks("Ada 7 pecahan uang kertas [1].", page) == (1,)
    assert marks("Ada 8 pecahan uang kertas yang diluncurkan di Jakarta [1].", page) is None


def test_a_sentence_without_a_mark_gets_one_when_a_source_says_the_same() -> None:
    page = source(1, AMOUNT)
    assert marks("Iuran peserta mandiri kelas 1 Rp150.000.", page, cited=()) == (1,)
    assert marks("Besarnya Rp150.000.", page, cited=()) == ()  # stated, but too short to tell
    assert marks("Besarnya Rp160.000.", page, cited=()) is None


# --- In the verifier ------------------------------------------------------------------------


def check(answer: str, *sources: Passage, evidence: bool = True, **nli) -> list[Decision]:  # noqa: ANN003
    verifier = Verifier(StubNli(**nli), NLI_SETTINGS, evidence=evidence)
    return verifier.check(answer, sources, "Berapa iurannya?")


def test_the_first_layer_keeps_its_rules() -> None:
    pages = source(1, FEES), source(2, AMOUNT)
    (old,) = check("Iuran kelas 1 Rp150.000 [1].", *pages, evidence=False)
    assert not old.supported and old.marks is None and "marks" not in old.trace()
    (new,) = check("Iuran kelas 1 Rp150.000 [1].", *pages)
    assert new.supported and new.marks == (2,) and new.trace()["marks"] == [2]


def test_the_contradiction_model_sees_the_right_passage() -> None:
    nli = StubNli()
    verifier = Verifier(nli, NLI_SETTINGS, evidence=True)
    verifier.check("Iuran kelas 1 Rp150.000 [1].", [source(1, FEES), source(2, AMOUNT)], "?")
    assert nli.asked[0][0] == [AMOUNT]


def test_a_sum_the_answer_shows_still_counts() -> None:
    page = source(1, "Pendapatan semester I Rp30 miliar. Pendapatan sembilan bulan Rp45 miliar.")
    answer = "Rp45 miliar dikurangi Rp30 miliar [1]. Jadi kuartal III Rp15 miliar [1]."
    assert all(d.supported for d in check(answer, page))
    assert not all(d.supported for d in check("Jadi kuartal III Rp15 miliar [1].", page))


def test_corrected_marks_are_written_into_the_answer() -> None:
    answer = "Iuran kelas 1 Rp150.000 [1]. Tarif lain Rp999.000 [1]."
    decisions = check(answer, source(1, FEES), source(2, AMOUNT))
    assert drop_unsupported(answer, decisions) == "Iuran kelas 1 Rp150.000 [2]."


@pytest.mark.parametrize(
    ("sentence", "numbers", "expected"),
    [
        ("Naik 5% [1].", (2,), "Naik 5% [2]."),
        ("Naik 5%. [1]", (1, 3), "Naik 5%. [1][3]"),
        ("Naik 5% [1] dan 6% [2].", (4,), "Naik 5% [4] dan 6%."),
        ("Naik 5%.", (2,), "Naik 5% [2]."),
        ("Naik 5%", (2,), "Naik 5% [2]."),
    ],
)
def test_with_marks(sentence: str, numbers: tuple[int, ...], expected: str) -> None:
    assert with_marks(sentence, numbers) == expected
