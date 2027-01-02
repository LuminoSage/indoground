"""The model as a second reader: only what can be proven counts (layer 0.3, SPEC 11 step 4)."""

from __future__ import annotations

import pytest

from indoground.layer.passages import Passage
from indoground.layer.second_reader import read_copied, reader_messages

TRILIUN = 10**12


def passage(text: str, number: int = 1) -> Passage:
    return Passage(
        number=number,
        chunk_id=f"d{number}#1",
        title="Ringkasan kinerja",
        publisher="PT Samudra Uji Tbk (fiktif)",
        url=None,
        published=None,
        text=text,
    )


REPORT = passage(
    "Ringkasan (dalam miliar rupiah)\n"
    "Setelah disesuaikan, pendapatan 9M 2030 tercatat Rp7,4 triliun dan pada 1H 2030 Rp4,9 "
    "triliun.\n"
    "Bisnis logistik tumbuh pesat, dengan pendapatan Rp1,2 triliun pada 9M 2030.\n"
    "Pendapatan 9M 2030 naik Rp0,4 triliun dari tahun sebelumnya.\n"
    "Uraian | 9M 2030 | 9M 2029\n"
    "Pendapatan setelah eliminasi | 7.400 | 7.000\n"
)


def copied(*lines: str, report: Passage = REPORT, metric: str = "pendapatan") -> list[object]:
    result = read_copied("\n".join(lines), metric, [report])
    return [*((*f.period, int(f.value)) for f in result.figures), *result.refused]


def test_a_proven_line_counts() -> None:
    line = "sembilan bulan 2030 | Rp7,4 triliun | pendapatan 9M 2030 tercatat Rp7,4 triliun"
    assert copied(line) == [("9M", 2030, 74 * TRILIUN // 10)]


def test_the_form_of_the_reply_may_differ_a_little() -> None:
    lines = (
        "Berikut angkanya:",
        "- 1H 2030 | Rp4,9 triliun | **pendapatan 9M 2030  tercatat Rp7,4 triliun dan pada 1H 2030"
        ' Rp4,9 triliun."',
    )
    assert copied(*lines) == [("1H", 2030, 49 * TRILIUN // 10)]


def test_a_column_of_a_table() -> None:
    row = "Pendapatan setelah eliminasi | 7.400 | 7.000"
    assert copied(f"9M 2029 | 7.000 | {row}") == [("9M", 2029, 7 * TRILIUN)]
    assert copied(f"9M 2030 | 7.000 | {row}") == ["period"]


@pytest.mark.parametrize(
    ("line", "reason"),
    [
        ("9M 2030 | Rp7,4 triliun | pendapatan sembilan bulan sebesar Rp7,4 triliun", "quote"),
        ("9M 2030 | Rp7,5 triliun | pendapatan 9M 2030 tercatat Rp7,4 triliun", "amount"),
        ("Q3 2030 | Rp7,4 triliun | pendapatan 9M 2030 tercatat Rp7,4 triliun", "period"),
        ("2030 | Rp7,4 triliun | pendapatan 9M 2030 tercatat Rp7,4 triliun", "period"),
        ("9M 2030 | Rp1,2 triliun | dengan pendapatan Rp1,2 triliun pada 9M 2030", "part"),
        ("9M 2030 | Rp0,4 triliun | Pendapatan 9M 2030 naik Rp0,4 triliun", "difference"),
        ("9M 2030 | Rp7,4 triliun | Rp7,4 triliun", "quote"),  # the amount alone proves nothing
    ],
)
def test_what_cannot_be_proven_does_not_count(line: str, reason: str) -> None:
    assert copied(line) == [reason]


def test_another_measure_does_not_count() -> None:
    line = "9M 2030 | Rp7,4 triliun | pendapatan 9M 2030 tercatat Rp7,4 triliun"
    assert copied(line, metric="laba bersih") == ["measure"]


def test_an_amount_without_any_measure_near_it_does_not_count() -> None:
    report = passage("Kinerja 9M 2030 tercatat Rp7,4 triliun.")
    line = "9M 2030 | Rp7,4 triliun | Kinerja 9M 2030 tercatat Rp7,4 triliun"
    assert copied(line, report=report) == ["measure"]


def test_code_has_the_last_word_about_a_period_it_can_read() -> None:
    report = passage(
        "Menutup kuartal III 2030, pendapatan sembilan bulan pertama 2030 mencapai Rp7,4 triliun."
    )
    assert copied(f"Q3 2030 | Rp7,4 triliun | {report.text}", report=report) == ["period"]


@pytest.mark.parametrize("reply", ["TIDAK ADA", "", "Pendapatan tidak disebut.", "a | b | c"])
def test_a_reply_without_figures(reply: str) -> None:
    assert read_copied(reply, "pendapatan", [REPORT]).figures == ()


def test_a_long_reply_ends_somewhere() -> None:
    line = "sembilan bulan 2030 | Rp7,4 triliun | pendapatan 9M 2030 tercatat Rp7,4 triliun"
    result = read_copied("\n".join([line] * 500), "pendapatan", [REPORT])
    assert len(result.figures) == 1


def test_the_prompt_asks_to_copy_and_holds_the_report() -> None:
    [message] = reader_messages("laba bersih", [REPORT, passage("Halaman dua.", 2)])
    assert message["role"] == "user"
    assert "laba bersih seluruh perusahaan" in message["content"]
    assert "Jangan menghitung" in message["content"]
    assert REPORT.text in message["content"] and "Halaman dua." in message["content"]
