"""Reading periods and figures from many styles of report (layer 0.3, SPEC 11 step 4).

Every text here is made up. The questions of `data/heldout_companies` are never used in a test of
the layer.
"""

from __future__ import annotations

import pytest

from indoground.layer.passages import Passage
from indoground.layer.report_periods import dated_periods, find_report_periods
from indoground.layer.reports import Reading, heading_unit, read_report

JUTA, MILIAR, TRILIUN = 10**6, 10**9, 10**12


def passage(text: str, publisher: str = "PT Samudra Uji Tbk (fiktif)", title: str = "") -> Passage:
    return Passage(
        number=1,
        chunk_id="doc#1",
        title=title or "Ringkasan kinerja",
        publisher=publisher,
        published=None,
        url=None,
        text=text,
    )


def read(text: str) -> Reading:
    return read_report(passage(text))


def found(text: str, metric: str = "pendapatan") -> dict[str, int]:
    return {
        f"{f.period[0]}-{f.period[1]}": int(f.value)
        for f in read(text).figures
        if f.metric == metric
    }


# --- Periods ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("dari Juli sampai akhir September 2030", [("Q3", 2030)]),
        ("sejak April hingga Juni 2030", [("Q2", 2030)]),
        ("dari awal tahun sampai September 2030", [("9M", 2030)]),
        ("awal 2030 hingga akhir Juni", [("1H", 2030)]),
        ("tiga bulan pertama 2030", [("Q1", 2030)]),
        ("enam bulan pertama tahun 2030", [("1H", 2030)]),
        ("hingga akhir September 2030", [("9M", 2030)]),
        ("sampai dengan 30 Juni 2030", [("1H", 2030)]),
        ("kuartal III-2030", [("Q3", 2030)]),
        ("TW II 2030", [("Q2", 2030)]),
        ("9M/2030 dan 3M30", [("9M", 2030), ("Q1", 2030)]),
        ("sepanjang 2030", [("FY", 2030)]),
        ("pada tahun 2030", [("FY", 2030)]),
        ("kuartal I tahun 2030", [("Q1", 2030)]),
        ("sembilan bulan pertama 2030 dan 2029", [("9M", 2030), ("9M", 2029)]),
        ("tiga bulan pertama 2030 (Januari–Maret)", [("Q1", 2030)]),
        ("Agustus sampai Oktober 2030", []),
        ("rapat pada 3 Juni 2030", []),
    ],
)
def test_periods(text: str, expected: list[tuple[str, int]]) -> None:
    assert [(p.code, p.year) for p in find_report_periods(text)] == expected


def test_a_year_that_points_back_is_not_a_whole_year() -> None:
    text = "pendapatan Januari–September 2030 dibanding periode yang sama tahun 2029"
    assert [(p.code, p.year) for p in find_report_periods(text)] == [("9M", 2030)]
    assert [(p.code, p.year) for p in dated_periods(text)] == [("9M", 2030), ("9M", 2029)]


def test_a_period_without_a_year_takes_the_year_of_the_sentence() -> None:
    text = "Pada semester I 2030 ada A, pada kuartal III ada B."
    assert [(p.code, p.year) for p in dated_periods(text)] == [("1H", 2030), ("Q3", 2030)]
    assert [(p.code, p.year) for p in dated_periods("pada kuartal III", 2031)] == [("Q3", 2031)]
    assert dated_periods("pada kuartal III") == []


# --- What it reads ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "unit"),
    [
        ("(dalam jutaan rupiah)", 6),
        ("Disajikan dalam ribuan Rupiah, kecuali dinyatakan lain", 3),
        ("(Rp miliar)", 9),
        ("dalam miliar Rp", 9),
        ("in millions of rupiah", 6),
        ("Pendapatan Rp5 miliar", None),
        ("dalam ribuan ton", None),
        ("dalam jutaan dolar AS", None),
    ],
)
def test_the_unit_in_a_heading(text: str, unit: int | None) -> None:
    assert heading_unit(text) == unit


def test_a_list_with_the_unit_in_the_heading() -> None:
    text = (
        "Ringkasan (dalam jutaan rupiah)\n"
        "- Pendapatan, 9 bulan yang berakhir 30 September 2030: 4.015.200\n"
        "- Pendapatan, 6 bulan yang berakhir 30 Juni 2030: 2.610.900\n"
        "- Laba bersih Januari–Juni 2030: 161.200\n"
    )
    assert found(text) == {"9M-2030": 4_015_200 * JUTA, "1H-2030": 2_610_900 * JUTA}
    assert found(text, "laba bersih") == {"1H-2030": 161_200 * JUTA}


def test_a_table_with_columns() -> None:
    text = (
        "Laporan laba rugi (dalam miliar rupiah)\n"
        "Uraian | Catatan | 9M 2030 | 9M 2029 | Kuartal III 2030\n"
        "Pendapatan | 21 | 7.410,5 | 6.980,2 | 2.501,4\n"
        "Beban pokok pendapatan | 22 | 4.100,0 | 3.900,0 | 1.400,0\n"
        "Laba usaha | | 1.020,0 | 950,1 | 340,0\n"
        "Laba bersih per saham | | 1.200 | 1.100 | 400\n"
    )
    assert found(text) == {
        "9M-2030": 74_105 * MILIAR // 10,
        "9M-2029": 69_802 * MILIAR // 10,
        "Q3-2030": 25_014 * MILIAR // 10,
    }
    assert found(text, "laba usaha")["9M-2030"] == 1020 * MILIAR
    assert found(text, "laba bersih") == {}
    assert next(f for f in read(text).figures if f.period[0] == "Q3").three_months


def test_columns_that_only_say_quarter_are_not_taken_for_three_months() -> None:
    text = "(dalam miliar rupiah)\nUraian Kuartal III 2030 Kuartal III 2029\nPendapatan 7.410 6.980"
    assert found(text) == {"Q3-2030": 7410 * MILIAR, "Q3-2029": 6980 * MILIAR}
    assert not any(f.three_months for f in read(text).figures)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (  # the amount stands before its period
            "Perseroan membukukan pendapatan Rp21,26 triliun sepanjang tahun 2030. Dari jumlah "
            "itu, Rp10,15 triliun diperoleh pada semester I 2030 dan Rp15,48 triliun pada "
            "sembilan bulan pertama 2030.",
            {"FY-2030": 21.26, "1H-2030": 10.15, "9M-2030": 15.48},
        ),
        (  # a comparison with the year before
            "Pendapatan sembilan bulan pertama 2030 naik 10% menjadi Rp5,5 triliun dari "
            "Rp5 triliun pada periode yang sama tahun lalu.",
            {"9M-2030": 5.5, "9M-2029": 5.0},
        ),
        (  # from ... to ...
            "Pendapatan 9M 2030 naik dari Rp5 triliun pada periode yang sama 2029 menjadi "
            "Rp5,5 triliun.",
            {"9M-2030": 5.5, "9M-2029": 5.0},
        ),
        (  # two periods, two amounts
            "Pendapatan pada kuartal I 2030 dan semester I 2030 masing-masing Rp1,2 triliun dan "
            "Rp2,5 triliun.",
            {"Q1-2030": 1.2, "1H-2030": 2.5},
        ),
        (  # a sentence about the period just named
            "Pada semester I 2030, laba bersih perseroan Rp0,4 triliun. Pendapatannya mencapai "
            "Rp2,5 triliun.",
            {"1H-2030": 2.5},
        ),
        (  # a list under a heading
            "Kinerja semester I 2030:\n• Pendapatan: Rp2,5 triliun\n• Laba bersih: Rp0,4 triliun",
            {"1H-2030": 2.5},
        ),
        (  # lines broken by the PDF
            "Pendapatan perseroan mencapai\nRp2,5 triliun pada semester I\n2030, naik dari\n"
            "Rp2,1 triliun pada semester I 2029.",
            {"1H-2030": 2.5, "1H-2029": 2.1},
        ),
        (  # the measure after the amount
            "Pada semester I 2030 tercatat Rp2,5 triliun pendapatan.",
            {"1H-2030": 2.5},
        ),
        (  # two measures share a verb
            "Pendapatan dan laba bersih semester I 2030 masing-masing Rp2,5 triliun dan "
            "Rp0,4 triliun.",
            {"1H-2030": 2.5},
        ),
        (
            "Hingga akhir Juni 2030 pendapatan kumulatifnya Rp2,5 triliun; tiga bulan pertama "
            "2030 mencatat penjualan Rp1,2 triliun.",
            {"1H-2030": 2.5, "Q1-2030": 1.2},
        ),
    ],
)
def test_sentences(text: str, expected: dict[str, float]) -> None:
    assert found(text) == {k: round(v * 100) * TRILIUN // 100 for k, v in expected.items()}


def test_two_measures_keep_their_own_amounts() -> None:
    text = "Pendapatan dan laba bersih 9M 2030 mencapai Rp5 triliun dan Rp1 triliun."
    assert found(text) == {"9M-2030": 5 * TRILIUN}
    assert found(text, "laba bersih") == {"9M-2030": TRILIUN}


def test_the_words_that_prove_three_months() -> None:
    text = (
        "Pendapatan Rp412,6 miliar pada kuartal III 2030 saja, dibandingkan Rp388,1 miliar pada "
        "kuartal III 2029."
    )
    assert all(f.three_months for f in read(text).figures)
    text = "Menutup kuartal III 2030, pendapatan perseroan Rp1,2 triliun."
    assert not any(f.three_months for f in read(text).figures)


# --- What it must not take for the company's figure ---------------------------------------------

UNSAFE = [
    "Segmen logistik mencatat pendapatan Rp1,2 triliun pada semester I 2030.",
    "Untuk segmen logistik, pendapatan semester I 2030 mencapai Rp1,2 triliun.",
    "Segmen logistik tumbuh pesat. Pendapatannya mencapai Rp1,2 triliun pada semester I 2030.",
    "Segmen logistik:\n- Pendapatan semester I 2030: Rp1,2 triliun",
    "Pendapatan segmen logistik semester I 2030 mencapai Rp1,2 triliun.",
    "Pendapatan ekspor mencapai Rp1,2 triliun pada semester I 2030.",
    "Pendapatan bunga bersih Rp1,2 triliun pada semester I 2030.",
    "Perseroan menargetkan pendapatan Rp1,2 triliun pada semester I 2030.",
    "Target pendapatan semester I 2030 adalah Rp1,2 triliun.",
    "Beban pokok pendapatan semester I 2030 sebesar Rp1,2 triliun.",
    "Pendapatan semester I 2030 naik Rp1,2 triliun.",
    "Pendapatan semester I 2030 Rp1,2 triliun lebih tinggi dari tahun sebelumnya.",
    "Pendapatan tumbuh, sedangkan total aset per 30 Juni 2030 mencapai Rp1,2 triliun.",
    "PT Lain Sekali Tbk membukukan pendapatan Rp1,2 triliun pada semester I 2030.",
    "Anak usaha perseroan membukukan pendapatan Rp1,2 triliun pada semester I 2030.",
    "Pendapatan semester I 2030 mencapai lebih dari Rp1,2 triliun.",
    "Pendapatan Rp1,2 triliun pada semester I 2030 berasal dari ekspor.",
    "Pendapatan mencapai 1,2 miliar dolar AS pada semester I 2030.",
    "Kinerja semester I 2030 solid. Bisnis jasa keuangan tumbuh, dengan pendapatan Rp1,2 triliun.",
    "Kinerja semester I 2030 solid. Toko daring kami meraih pendapatan Rp1,2 triliun.",
    "Pendapatan per bulan pada semester I 2030 Rp1,2 triliun.",
]


@pytest.mark.parametrize("text", UNSAFE)
def test_other_amounts_are_left_alone(text: str) -> None:
    assert found(text) == {}


def test_a_loss_is_not_a_profit() -> None:
    reading = read("Rugi bersih semester I 2030 Rp0,2 triliun, dari laba bersih Rp0,1 triliun.")
    assert reading.figures == []
    assert not reading.complete_for("laba bersih")


@pytest.mark.parametrize(
    "text",
    [
        "Pendapatan naik dari Rp5 triliun.",
        "Pendapatan neto disesuaikan semester I 2030 Rp5 triliun.",
        "Pendapatan semester I 2030: 5.120.400",  # no unit anywhere
        "Pendapatan semester I 2030 naik Rp0,5 triliun.",
        "Pendapatan semester I 2030 USD 120 juta.",
        "Semester I 2030 menyumbang pendapatan Rp5 triliun.",
        # The quarter has no year, and the year of the other period need not be its own.
        "Pada 2029 ada pandemi. Pada kuartal III, pendapatan Rp3 triliun dari total 9M 2030.",
    ],
)
def test_what_is_not_clear_is_counted(text: str) -> None:
    reading = read(text)
    assert reading.figures == []
    assert not reading.complete_for("pendapatan")


def test_a_report_that_was_read_to_the_end() -> None:
    reading = read("Pendapatan semester I 2030 Rp5 triliun. Perseroan membuka 12 cabang baru.")
    assert reading.complete_for("pendapatan")
    assert reading.complete_for("laba bersih")
