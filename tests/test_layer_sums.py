"""Sums over stated periods, and the proof that a report leaves the answer open (layer 0.3)."""

from __future__ import annotations

from decimal import Decimal
from itertools import product

import pytest

from indoground.layer.passages import Passage
from indoground.layer.period import Calculation
from indoground.layer.reports import Stated
from indoground.layer.sums import (
    QUARTERS,
    Gap,
    derive,
    known_figures,
    read_report_request,
    work_out,
)

COMPANY = "PT Samudra Uji Tbk (fiktif)"
MILIAR = 10**9


def passage(text: str, number: int = 1, publisher: str = COMPANY) -> Passage:
    return Passage(
        number=number,
        chunk_id=f"d{number}#1",
        title="Ringkasan kinerja",
        publisher=publisher,
        published=None,
        url=None,
        text=text,
    )


def stated(code: str, miliar: str, year: int = 2030, alone: bool = True, step: int = 1) -> Stated:
    value = Decimal(miliar) * MILIAR
    return Stated(
        metric="pendapatan",
        period=(code, year),
        value=value,
        scale="miliar",
        source=1,
        three_months=alone,
        step=Decimal(step) * MILIAR,
    )


def ask(question: str, *texts: str) -> Calculation | Gap | None:
    request = read_report_request(question)
    assert request is not None
    return work_out(question, [passage(t, n) for n, t in enumerate(texts, 1)], request)


# --- Every direction ----------------------------------------------------------------------------

YEAR = {"Q1": 100, "Q2": 130, "Q3": 170, "Q4": 210}
TOTALS = {
    code: sum(part * amount for part, amount in zip(row, YEAR.values(), strict=True))
    for code, row in QUARTERS.items()
}


@pytest.mark.parametrize(("target", "a", "b"), list(product(QUARTERS, repeat=3)))
def test_two_stated_periods_give_a_third_or_nothing(target: str, a: str, b: str) -> None:
    """Whatever comes out is right, and it comes out whenever a sum or difference gives it."""
    known = known_figures([stated(code, str(TOTALS[code])) for code in {a, b}], "pendapatan")
    amount = derive(known, (target, 2030))
    rows = {code: QUARTERS[code] for code in {a, b}}
    possible = any(
        tuple(x * p + y * q for p, q in zip(rows[a], rows[b], strict=True)) == QUARTERS[target]
        for x, y in product((-1, 0, 1), repeat=2)
    )
    if a == b and target != a:
        possible = False
    assert (amount is not None) == possible
    if amount:
        assert amount.value == TOTALS[target] * MILIAR


def test_a_year_minus_three_quarters() -> None:
    known = known_figures(
        [stated(c, str(TOTALS[c])) for c in ("FY", "Q1", "Q2", "Q3")], "pendapatan"
    )
    amount = derive(known, ("Q4", 2030))
    assert amount is not None and amount.value == 210 * MILIAR
    assert [t.sign for t in amount.terms] == [1, -1, -1, -1]


def test_other_years_and_measures_stay_out() -> None:
    known = known_figures([stated("9M", "400"), stated("1H", "230", 2029)], "pendapatan")
    assert derive(known, ("Q3", 2030)) is None
    assert known_figures([stated("9M", "400")], "laba bersih").figures == {}


def test_figures_that_contradict_each_other_give_no_answer() -> None:
    known = known_figures([stated("9M", "400"), stated("9M", "415")], "pendapatan")
    assert ("9M", 2030) in known.doubtful
    assert derive(known, ("9M", 2030)) is None
    # The stated quarter does not fit the totals.
    figures = [stated("9M", "400"), stated("1H", "230"), stated("Q3", "150")]
    assert derive(known_figures(figures, "pendapatan"), ("Q3", 2030)) is None


def test_the_more_exact_figure_is_used() -> None:
    known = known_figures([stated("9M", "400", step=100), stated("9M", "412")], "pendapatan")
    assert known.figures[("9M", 2030)].value == 412 * MILIAR


def test_nine_months_under_the_name_of_a_quarter() -> None:
    """Press releases write "menutup kuartal III, pendapatan Rp400 miliar"."""
    figures = [stated("Q3", "400", alone=False), stated("1H", "230"), stated("9M", "400")]
    known = known_figures(figures, "pendapatan")
    assert ("Q3", 2030) not in known.figures
    amount = derive(known, ("Q3", 2030))
    assert amount is not None and amount.value == 170 * MILIAR
    # With nothing to compare it with, it stays a doubt.
    known = known_figures([stated("Q3", "400", alone=False)], "pendapatan")
    assert known.doubtful == {("Q3", 2030)}


# --- From question to answer --------------------------------------------------------------------


def test_the_working_is_shown_with_its_sources() -> None:
    result = ask(
        "Berapa pendapatan Samudra Uji dari awal tahun sampai Juni 2030?",
        "Pendapatan sembilan bulan pertama 2030 mencapai Rp1.240,5 miliar.",
        "Pendapatan kuartal III 2030 saja Rp430,2 miliar.",
    )
    assert isinstance(result, Calculation)
    assert result.result_text == "Rp810,3 miliar"
    assert result.sources == (1, 2)
    assert "Rp1.240,5 miliar − Rp430,2 miliar = Rp810,3 miliar [1][2]" in result.lines[0]


def test_growth_on_top_of_two_sums() -> None:
    result = ask(
        "Pendapatan Samudra Uji kuartal II 2030 naik atau turun berapa persen dibanding kuartal"
        " II 2029?",
        "Pendapatan semester I 2030 Rp230 miliar dan pada semester I 2029 Rp240 miliar.",
        "Pendapatan kuartal I 2030 Rp100 miliar, sedangkan pada kuartal I 2029 Rp90 miliar.",
    )
    assert isinstance(result, Calculation)
    assert result.result_text == "turun 13,33%"
    assert len(result.lines) == 3


def test_a_gap_names_what_the_report_does_say() -> None:
    result = ask(
        "Berapa pendapatan Samudra Uji pada kuartal III 2030 saja?",
        "Pendapatan sembilan bulan pertama 2030 mencapai Rp400 miliar.",
    )
    assert isinstance(result, Gap)
    assert "sembilan bulan pertama 2030" in result.lines[0]
    assert "Rp400 miliar [1]" in result.lines[0]
    assert "kuartal III 2030" in result.lines[1]


def test_a_measure_that_is_never_mentioned() -> None:
    result = ask(
        "Berapa EBITDA Samudra Uji pada semester I 2030?",
        "Pendapatan semester I 2030 mencapai Rp400 miliar.",
    )
    assert isinstance(result, Gap)
    assert result.values == ()
    assert "tidak disebut" in result.lines[0]


@pytest.mark.parametrize(
    "text",
    [
        # A figure that was not clear.
        "Pendapatan 9M 2030 Rp400 miliar. Pendapatan disesuaikan semester I 2030 Rp230 miliar.",
        # The change is stated in percent, so another way may lead to the answer.
        "Pendapatan 9M 2030 Rp400 miliar, atau 74% lebih tinggi dari semester I 2030.",
        # Only a part of the measure: the report does speak of it.
        "Segmen logistik mencatat pendapatan Rp1,2 triliun pada semester I 2030.",
        # Nobody knows whether this is three or nine months.
        "Menutup kuartal III 2030, pendapatan perseroan Rp400 miliar.",
    ],
)
def test_no_gap_is_claimed_while_something_is_unclear(text: str) -> None:
    assert ask("Berapa pendapatan Samudra Uji pada kuartal III 2030 saja?", text) is None


def test_only_the_company_of_the_question() -> None:
    request = read_report_request("Berapa pendapatan Samudra Uji pada semester I 2030?")
    assert request is not None
    other = passage("Pendapatan semester I 2030 Rp400 miliar.", publisher="PT Lain Sekali Tbk")
    assert work_out("Berapa pendapatan Samudra Uji pada semester I 2030?", [other], request) is None


@pytest.mark.parametrize(
    ("question", "period", "base"),
    [
        ("Pendapatan Samudra dari Juli sampai akhir September 2030?", ("Q3", 2030), None),
        ("Pendapatan Samudra dari awal tahun sampai September 2030?", ("9M", 2030), None),
        ("Penjualan Samudra tiga bulan pertama 2030 berapa?", ("Q1", 2030), None),
        (
            "Omzet Samudra Januari–September 2030 naik berapa persen dibanding periode yang sama"
            " tahun 2029?",
            ("9M", 2030),
            ("9M", 2029),
        ),
    ],
)
def test_more_ways_to_ask(question: str, period: tuple[str, int], base: object) -> None:
    request = read_report_request(question)
    assert request is not None
    assert (request.metric, request.period, request.base) == ("pendapatan", period, base)
