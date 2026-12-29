"""Period calculator and guard (SPEC 11 step 4), on made-up companies and figures."""

from __future__ import annotations

import datetime as dt
from dataclasses import replace
from decimal import Decimal

import pytest

from indoground.layer.passages import Passage
from indoground.layer.period import (
    PeriodRequest,
    calculate,
    check_period,
    company_match,
    company_of,
    read_figures,
    read_request,
)

MAJU = "PT Maju Jaya Tbk"


def passage(text: str, number: int = 1, publisher: str = MAJU) -> Passage:
    return Passage(
        number=number,
        chunk_id=f"d{number}#001",
        title="Laporan",
        publisher=publisher,
        url=f"https://contoh.example/{number}",
        published=dt.date(2030, 10, 30),
        text=text,
    )


NINE = "Maju Jaya membukukan pendapatan Rp9,40 triliun untuk sembilan bulan pertama 2030."
HALF = "Pada semester I 2030 (Januari–Juni), pendapatan Maju Jaya mencapai Rp6,15 triliun."
FIRST = "Pendapatan kuartal I 2030 tercatat Rp2.950 miliar."


# --- Reading the question -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("question", "metric", "period", "base", "growth"),
    [
        ("Berapa pendapatan Maju Jaya kuartal III 2030?", "pendapatan", "Q3-2030", None, False),
        ("Laba bersih Maju Jaya Q2 2030 aja", "laba bersih", "Q2-2030", None, False),
        # A period the user rules out is not the one asked for.
        (
            "Penjualan Maju Jaya kuartal III 2030, bukan yang sembilan bulan 2030, berapa?",
            "pendapatan",
            "Q3-2030",
            None,
            False,
        ),
        ("Laba bersih Maju Jaya 9M 2030?", "laba bersih", "9M-2030", None, False),
        (
            "Berapa persen kenaikan laba bersih Maju Jaya kuartal I 2030 (YoY)?",
            "laba bersih",
            "Q1-2030",
            "Q1-2029",
            True,
        ),
        (
            "Pendapatan Maju Jaya kuartal I 2030 naik berapa dari kuartal sebelumnya?",
            "pendapatan",
            "Q1-2030",
            "Q4-2029",
            True,
        ),
        (
            "Dibanding kuartal II 2030, pendapatan Maju Jaya di kuartal III 2030 berubah"
            " berapa persen?",
            "pendapatan",
            "Q3-2030",
            "Q2-2030",
            True,
        ),
        (
            "Pendapatan Maju Jaya semester I 2030 tumbuh berapa persen dari periode yang sama"
            " tahun lalu?",
            "pendapatan",
            "1H-2030",
            "1H-2029",
            True,
        ),
        # A change against an unnamed period is left to the model.
        (
            "Berapa persen laba usaha Maju Jaya naik di Q3 2030?",
            "laba usaha",
            "Q3-2030",
            None,
            True,
        ),
    ],
)
def test_read_request(
    question: str, metric: str, period: str, base: str | None, growth: bool
) -> None:
    request = read_request(question)
    assert request is not None
    assert (request.metric, "-".join(map(str, request.period)), request.growth) == (
        metric,
        period,
        growth,
    )
    assert (request.base and "-".join(map(str, request.base))) == base


@pytest.mark.parametrize(
    "question",
    [
        "Berapa inflasi kuartal III 2030?",  # no company measure
        "Berapa pendapatan Maju Jaya?",  # no period
        "Berapa pendapatan Maju Jaya kuartal lalu?",  # no year
    ],
)
def test_no_request(question: str) -> None:
    assert read_request(question) is None


# --- Reading the passages -------------------------------------------------------------------


T, B = "0" * 12, "0" * 9


def _figures(text: str) -> list[tuple[str, str, str]]:
    return [
        (f.metric, "-".join(map(str, f.period)), str(f.value)) for f in read_figures(passage(text))
    ]


@pytest.mark.parametrize(
    ("text", "figures"),
    [
        (NINE, [("pendapatan", "9M-2030", "9400000000000")]),
        (HALF, [("pendapatan", "1H-2030", "6150000000000")]),
        # Two amounts, each followed by its period.
        (
            "Maju Jaya mencatat pendapatan Rp6 triliun pada semester I 2030 dan Rp9 triliun pada"
            " sembilan bulan pertama 2030.",
            [
                ("pendapatan", "1H-2030", "6000000000000"),
                ("pendapatan", "9M-2030", "9000000000000"),
            ],
        ),
        # "Periode yang sama" repeats the period with another year.
        (
            "Untuk tiga bulan yang berakhir 30 September 2030, laba bersih Rp500 miliar, naik 25%"
            " dari Rp400 miliar pada periode yang sama 2029.",
            [
                ("laba bersih", "Q3-2030", "500000000000"),
                ("laba bersih", "Q3-2029", "400000000000"),
            ],
        ),
        # A comparison figure whose period is not written is skipped.
        (
            "Pada kuartal I 2030 laba bersih Rp500 miliar, naik 25% dari Rp400 miliar.",
            [("laba bersih", "Q1-2030", "500000000000")],
        ),
        # Two measures in one sentence.
        (
            "Pada 9M 2030 pendapatan mencapai Rp9 triliun dan laba bersih Rp1 triliun.",
            [
                ("pendapatan", "9M-2030", "9000000000000"),
                ("laba bersih", "9M-2030", "1000000000000"),
            ],
        ),
        # Not the company's own total: a segment, a kind of income, a per-share figure.
        ("Pendapatan bunga kuartal I 2030 sebesar Rp3 triliun.", []),
        ("Pendapatan segmen logistik pada kuartal I 2030 sebesar Rp3 triliun.", []),
        ("Pendapatan Toko Sinar kuartal I 2030 sebesar Rp3 triliun.", []),
        ("Laba bersih per saham kuartal I 2030 sebesar Rp3 miliar.", []),
        # Another measure stands closer to the amount.
        ("Pendapatan kuartal I 2030 naik, utang turun menjadi Rp3 triliun.", []),
        ("Pendapatan mencapai Rp3 triliun.", []),  # no period
    ],
)
def test_read_figures(text: str, figures: list[tuple[str, str, str]]) -> None:
    assert _figures(text) == figures


@pytest.mark.parametrize(
    ("question", "company", "score"),
    [
        ("laba bersih BCA", "bank central asia", 1),
        ("laba bersih Bank Mandiri", "bank central asia", 0),
        ("Laba bersih Bank Mandiri kuartal I", "bank mandiri", 1),
        ("pendapatan maju jaya", "maju jaya", 2),
        ("Pendapatan Maju Jaya (MJYA) Kuartal III 2030", "maju jaya", 2),
        ("Pendapatan PT Maju Jaya Tbk", "maju jaya", 2),
        # Related or similar names are other companies.
        ("Pendapatan Maju Sentosa", "maju jaya", 0),
        ("Pendapatan Maju Jaya Otoparts", "maju jaya", 0),
        ("Laba bersih BCA Syariah", "bank central asia", 0),
        ("Laba bersih perusahaan itu", "maju jaya", 0),
    ],
)
def test_company_match(question: str, company: str, score: int) -> None:
    assert company_match(question, company) == score


def test_company_of() -> None:
    assert company_of(passage("", publisher="PT Telko Contoh (Persero) Tbk")) == "telko contoh"
    # The title names the company when someone else published the report.
    titled = replace(passage("", publisher="Bursa Contoh"), title="Kinerja PT MAJU JAYA TBK 2030")
    assert company_of(titled) == "maju jaya"


# --- Calculating ----------------------------------------------------------------------------


def test_a_quarter_from_two_totals() -> None:
    result = calculate(
        "Berapa pendapatan Maju Jaya pada kuartal III 2030?", [passage(NINE), passage(HALF, 2)]
    )
    assert result is not None
    assert result.lines == (
        "Pendapatan kuartal III 2030 = sembilan bulan pertama 2030 − semester I 2030"
        " = Rp9,4 triliun − Rp6,15 triliun = Rp3,25 triliun [1][2]",
    )
    assert (result.result, result.unit) == (Decimal(3_250_000_000_000), "IDR")
    assert result.sources == (1, 2)


def test_a_change_between_two_derived_quarters() -> None:
    passages = [passage(NINE), passage(HALF, 2), passage(FIRST, 3)]
    result = calculate("Pendapatan Maju Jaya Q3 2030 naik berapa persen dari Q2 2030?", passages)
    assert result is not None
    assert result.lines[1].endswith("= Rp6,15 triliun − Rp2.950 miliar = Rp3.200 miliar [2][3]")
    assert result.lines[2] == (
        "Perubahan kuartal III 2030 dibanding kuartal II 2030"
        " = (Rp3,25 triliun − Rp3.200 miliar) / Rp3.200 miliar × 100% = naik 1,56% [1][2][3]"
    )
    assert float(result.result) == pytest.approx(1.5625)


def test_a_fall_is_negative() -> None:
    text = "Laba bersih kuartal I 2030 Rp90 miliar. Laba bersih kuartal I 2029 Rp120 miliar."
    result = calculate(
        "Laba bersih Maju Jaya kuartal I 2030 berubah berapa persen YoY?", [passage(text)]
    )
    assert result is not None
    assert (result.result_text, float(result.result)) == ("turun 25%", -25.0)


def test_a_figure_the_source_states_is_not_recomputed() -> None:
    text = NINE + " Pendapatan kuartal III 2030 mencapai Rp3,3 triliun."
    result = calculate("Pendapatan Maju Jaya kuartal III 2030?", [passage(text), passage(HALF, 2)])
    assert result is not None
    assert result.lines == ("Pendapatan kuartal III 2030 = Rp3,3 triliun (tertulis di sumber) [1]",)


QUESTION = "Berapa pendapatan Maju Jaya kuartal III 2030?"
CLOSING = "Menutup kuartal III 2030, Maju Jaya membukukan pendapatan Rp9,4 triliun."


@pytest.mark.parametrize(
    ("texts", "result"),
    [
        # "Closing the third quarter with 9.4 trillion" is a nine-month total.
        ([CLOSING], None),
        ([CLOSING, HALF], None),
        ([CLOSING, NINE], None),
        ([CLOSING, NINE, HALF], None),
        # A figure for the quarter alone fits what else is known, or says so itself.
        ([CLOSING.replace("9,4", "3,2")], None),  # nothing to compare it with
        ([CLOSING.replace("9,4", "3,2"), HALF], "Rp3,2 triliun"),
        ([CLOSING.replace("9,4", "3,2"), NINE], "Rp3,2 triliun"),
        ([CLOSING.replace("9,4", "3,2"), NINE, HALF], "Rp3,2 triliun"),
        ([CLOSING.replace("9,4", "4,2"), NINE, HALF], None),  # 9.4 - 6.15 is not 4.2
        (["Untuk tiga bulan yang berakhir 30 September 2030, pendapatan Rp3,2 triliun."],
         "Rp3,2 triliun"),
    ],
)  # fmt: skip
def test_a_quarter_label_on_a_total_since_january(texts: list[str], result: str | None) -> None:
    found = calculate(QUESTION, [passage(text, n) for n, text in enumerate(texts, start=1)])
    assert (found.result_text if found else None) == result


def test_the_first_quarter_needs_no_proof() -> None:
    found = calculate("Pendapatan Maju Jaya kuartal I 2030?", [passage(FIRST)])
    assert found is not None and found.result_text == "Rp2.950 miliar"


@pytest.mark.parametrize(
    "passages",
    [
        [passage(NINE)],  # half of the inputs
        [passage(HALF)],
        # The wrong year for one of them.
        [passage(NINE), passage(HALF.replace("2030", "2029"), 2)],
        # Two reports disagree about the half year.
        [passage(NINE), passage(HALF, 2), passage(HALF.replace("6,15", "5,15"), 3)],
        # The totals belong to another company.
        [passage(NINE, 1, "PT Sumber Lain Tbk"), passage(HALF, 2, "PT Sumber Lain Tbk")],
        # Only half of them are this company's.
        [passage(NINE), passage(HALF.replace("Maju Jaya ", ""), 2, "PT Sumber Lain Tbk")],
        [passage(NINE), passage(HALF, 2, "PT Maju Jaya Otoparts Tbk")],
        # A total since January cannot shrink.
        [passage(NINE.replace("9,40", "5,40")), passage(HALF, 2)],
    ],
)
def test_no_calculation_when_the_sources_do_not_settle_it(passages: list[Passage]) -> None:
    assert calculate(QUESTION, passages) is None


def test_two_roundings_of_one_total_agree() -> None:
    exact = NINE.replace("Rp9,40 triliun", "Rp9.402 miliar")
    result = calculate(QUESTION, [passage(NINE), passage(exact, 2), passage(HALF, 3)])
    assert result is not None
    assert result.result == Decimal(3_252_000_000_000)


def test_a_loss_as_the_base_gives_no_percentage() -> None:
    text = "Laba bersih kuartal I 2030 Rp90 miliar. Rugi bersih kuartal I 2029 Rp120 miliar."
    question = "Laba bersih Maju Jaya kuartal I 2030 naik berapa persen YoY?"
    assert calculate(question, [passage(text)]) is None


# --- The guard ------------------------------------------------------------------------------


def _calculation():  # noqa: ANN202
    result = calculate(QUESTION, [passage(NINE), passage(HALF, 2)])
    assert result is not None
    return result


@pytest.mark.parametrize(
    ("answer", "ok"),
    [
        ("Pendapatan kuartal III 2030 sebesar Rp3,25 triliun [1][2].", True),
        ("Sebesar Rp3.250 miliar.", True),
        ("Sebesar Rp9,40 triliun [1].", False),  # nine months for the quarter
        ("Saya tidak tahu.", False),
    ],
)
def test_guard_with_a_calculation(answer: str, ok: bool) -> None:
    calculation = _calculation()
    problems = check_period(answer, calculation.request, calculation)
    assert (problems == []) == ok
    if not ok:
        assert "kuartal III 2030" in problems[0] and "Rp3,25 triliun" in problems[0]


def test_guard_reads_a_fall_with_or_without_a_sign() -> None:
    text = "Laba bersih kuartal I 2030 Rp90 miliar. Laba bersih kuartal I 2029 Rp120 miliar."
    question = "Laba bersih Maju Jaya kuartal I 2030 berubah berapa persen YoY?"
    calculation = calculate(question, [passage(text)])
    assert calculation is not None
    for answer in ("Turun 25%.", "Perubahannya -25%.", "Turun sekitar 25,1 persen."):
        assert check_period(answer, calculation.request, calculation) == []
    assert check_period("Turun 30%.", calculation.request, calculation)


def test_guard_without_a_calculation() -> None:
    request = PeriodRequest("pendapatan", ("Q3", 2030))
    assert check_period("Pada 9M 2030 pendapatan Rp9 triliun.", request, None)
    assert (
        check_period("Pada kuartal III 2030 Rp3 triliun; 9M 2030 Rp9 triliun.", request, None) == []
    )
    assert check_period("Datanya tidak ditemukan.", request, None) == []
    assert check_period("Apa saja.", None, None) == []
