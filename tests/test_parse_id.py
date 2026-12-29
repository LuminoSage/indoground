"""Indonesian number, money, time, date, zone, URL and math parsing (SPEC 9)."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest

from indoground.parse_id import (
    find_dates,
    find_math_values,
    find_named_sources,
    find_numbers,
    find_times,
    find_urls,
    has_date_mention,
    new_year_claim,
    normalize_zone,
    opening_sentence,
    parse_decimal,
    parse_period,
)

# --- opening_sentence -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Totalnya Rp86.956 miliar. Rinciannya: ...", "Totalnya Rp86.956 miliar"),
        ("Mulai pukul **20.00**. Sampai nanti!", "Mulai pukul **20.00**"),
        ("Hasilnya **Rp8.400.000.**\nRincian", "Hasilnya **Rp8.400.000"),
        ("Perhitungan:\n* 1 + 1", "Perhitungan"),
        ("\n\nHasilnya Rp5.000", "Hasilnya Rp5.000"),
        ("", ""),
    ],
)
def test_opening_sentence(text: str, expected: str) -> None:
    assert opening_sentence(text) == expected


# --- parse_decimal --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("17", "17"),
        ("4,65", "4.65"),
        ("13,4", "13.4"),
        ("2.040.000", "2040000"),
        ("4.650", "4650"),  # Indonesian thousands
        ("4.65", "4.65"),  # English decimal point
        ("2.5", "2.5"),
        ("0.500", "0.500"),  # leading zero: a decimal, never thousands
        ("1,500", "1.500"),  # one comma is a decimal comma
        ("2,040,000", "2040000"),  # English thousands
        ("2.040.000,50", "2040000.50"),
        ("2,040,000.50", "2040000.50"),
        ("13.050.000.000.000", "13050000000000"),
    ],
)
def test_parse_decimal(raw: str, expected: str) -> None:
    assert parse_decimal(raw) == Decimal(expected)


@pytest.mark.parametrize("raw", ["", "abc", "1.2.3", "12,34.5,6", "1.", ",5", "1.23.456"])
def test_parse_decimal_rejects_malformed(raw: str) -> None:
    assert parse_decimal(raw) is None


# --- find_numbers ---------------------------------------------------------------------------


def _values(text: str) -> list[tuple[float, str | None]]:
    return [(round(n.value, 6), n.unit) for n in find_numbers(text)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Rp4,65 triliun", [(4.65e12, "IDR")]),
        ("Rp4.650.000.000.000", [(4.65e12, "IDR")]),
        ("pendapatannya 4,65 T", [(4.65e12, None)]),
        ("Rp 2,4 juta", [(2.4e6, "IDR")]),
        ("Rp13.050 miliar", [(1.305e13, "IDR")]),
        ("4,65 triliun rupiah", [(4.65e12, "IDR")]),
        ("IDR 4,65 trillion", [(4.65e12, "IDR")]),
        ("Rp4.65 triliun", [(4.65e12, "IDR")]),
        ("Rp50rb", [(50000.0, "IDR")]),
        ("Rp2,5 M", [(2.5e9, "IDR")]),
        ("Harga akhirnya Rp2.040.000.", [(2040000.0, "IDR")]),
        ("Jawabannya 2.040.000", [(2040000.0, None)]),
        ("tumbuh 13,4%", [(13.4, "percent")]),
        ("tumbuh 13,4 persen", [(13.4, "percent")]),
        ("pertumbuhan -3,72%", [(-3.72, "percent")]),
        ("pertumbuhan −3,72%", [(-3.72, "percent")]),
        ("turun 2,5%", [(-2.5, "percent")]),
        ("mengalami penurunan sebesar 17,54%", [(-17.54, "percent")]),
        ("turun -2,5%", [(-2.5, "percent")]),
        ("naik 2,5%", [(2.5, "percent")]),
        ("Luasnya 154 cm²", [(154.0, "cm2")]),
        ("Luasnya 154 cm2.", [(154.0, "cm2")]),
        ("154 sentimeter persegi", [(154.0, "cm2")]),
        ("volumenya 1.728 cm³", [(1728.0, "cm3")]),
        ("3000 cm^3", [(3000.0, "cm3")]),
        ("Luas tanah 480 m²", [(480.0, "m2")]),
        ("panjangnya 12 cm", [(12.0, "cm")]),
        ("Jumlahnya 2000", [(2000.0, None)]),  # a value, not a year
        ("$\\boxed{2.040.000}$", [(2040000.0, None)]),
    ],
)
def test_find_numbers(text: str, expected: list[tuple[float, str | None]]) -> None:
    assert _values(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "pada kuartal III 2026",
        "kuartal 3 tahun 2026",
        "Q3 2026",
        "sembilan bulan pertama (9M) 2026",
        "laporan FY2025",
        "16 Desember 2026",  # dates are not values once masked; years alone are skipped
        "periode 2025–2026",
        "1. Hitung dulu",
        "5x dan 2x",
        "(2024)",
    ],
)
def test_find_numbers_skips_years_periods_and_markers(text: str) -> None:
    dates = [(d.start, d.end) for d in find_dates(text)]
    assert find_numbers(text, skip=dates) == []


def test_find_numbers_keeps_value_next_to_period() -> None:
    text = "Untuk kuartal III 2026 (YoY), nilainya 13,41%."
    assert _values(text) == [(13.41, "percent")]


def test_find_numbers_subtraction_is_not_negative() -> None:
    text = "Rp2.400.000 - Rp360.000 = Rp2.040.000"
    assert _values(text) == [(2.4e6, "IDR"), (360000.0, "IDR"), (2.04e6, "IDR")]


def test_find_numbers_reports_spans() -> None:
    text = "Nilainya Rp4,65 triliun."
    (number,) = find_numbers(text)
    assert text[number.start : number.end] == "Rp4,65 triliun"


# --- zones and times ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("WIB", "WIB"),
        ("WITA", "WITA"),
        ("WIT", "WIT"),
        ("UTC", "UTC"),
        ("GMT", "UTC"),
        ("UTC+7", "WIB"),
        ("UTC +8", "WITA"),
        ("GMT+9", "WIT"),
        ("UTC+5", "other"),
        ("Waktu Indonesia Timur", "WIT"),
        ("waktu indonesia tengah", "WITA"),
        (None, None),
        ("abc", None),
    ],
)
def test_normalize_zone(raw: str | None, expected: str | None) -> None:
    assert normalize_zone(raw) == expected


def _times(text: str) -> list[tuple[str, str | None]]:
    return [(t.time, t.zone) for t in find_times(text)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("pukul 17.30 WIT", [("17:30", "WIT")]),
        ("Sekarang pukul 17.30 WIT, Rabu", [("17:30", "WIT")]),
        ("jam 17:30", [("17:30", None)]),
        ("17.30 WIB", [("17:30", "WIB")]),
        ("17:30", [("17:30", None)]),
        ("pukul 08.30 UTC", [("08:30", "UTC")]),
        ("pukul 15.30 UTC+7", [("15:30", "WIB")]),
        ("jam 5 sore", [("17:00", None)]),
        ("pukul 1 siang WITA", [("13:00", "WITA")]),
        ("jam 12 malam", [("00:00", None)]),
        ("jam 2 malam", [("02:00", None)]),
        ("jam 8 malam WIB", [("20:00", "WIB")]),
        ("pukul 7 pagi", [("07:00", None)]),
        ("pukul 24.00", [("00:00", None)]),
        ("pukul 17.30, lalu", [("17:30", None)]),
        ("pkl. 09.15 WIB", [("09:15", "WIB")]),
        ("17.30 Waktu Indonesia Timur", [("17:30", "WIT")]),
        ("pukul **20.00 waktu setempat**", [("20:00", None)]),
        ("pukul **20.00** WITA", [("20:00", "WITA")]),
        ("**17.30** WIT", [("17:30", "WIT")]),
        ("2027-01-01T00:30:00+09:00", [("00:30", "WIT")]),
        ("**2026-12-16T18:55:00+08:00**.", [("18:55", "WITA")]),
        ("2026-12-16T22:30+0700", [("22:30", "WIB")]),
        ("2026-12-16 22:30:00+07:00", [("22:30", "WIB")]),
        ("2026-12-16T11:10:00Z", [("11:10", "UTC")]),
        ("2027-01-01T00:30:00 WIT", [("00:30", "WIT")]),
        ("2026-12-16T10:00:00-05:00", [("10:00", "other")]),
        ("2026-12-16T10:00:00+05:30", [("10:00", "other")]),
        ("2026-12-16 09:00-10:00 WIB", [("09:00", None), ("10:00", "WIB")]),
        (
            "di Makassar pukul 10.00 WITA, di Jayapura pukul 11.00 WIT.",
            [("10:00", "WITA"), ("11:00", "WIT")],
        ),
    ],
)
def test_find_times(text: str, expected: list[tuple[str, str | None]]) -> None:
    assert _times(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "butuh 2 jam 15 menit",
        "jam berapa sekarang?",
        "nilainya 4,65 triliun",
        "pukul 25.00",
        "jam 10 menit",
        "naik 17.30%",
        "zona waktu UTC+09:00",
        "2026-12-16T08:45:00",
        "jam **10** menit",
    ],
)
def test_find_times_ignores_non_times(text: str) -> None:
    assert find_times(text) == []


def test_find_times_dated_text_keeps_cue_after_day_number() -> None:
    assert _times("tanggal 16 pukul 17.30 WIT") == [("17:30", "WIT")]


# --- dates ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Rabu, 16 Desember 2026", dt.date(2026, 12, 16)),
        ("16 Des 2026", dt.date(2026, 12, 16)),
        ("1 Januari 2027", dt.date(2027, 1, 1)),
        ("tanggal 31 Desember 2026.", dt.date(2026, 12, 31)),
        ("16/12/2026", dt.date(2026, 12, 16)),
        ("16-12-2026", dt.date(2026, 12, 16)),
        ("2026-12-16", dt.date(2026, 12, 16)),
        ("2026-12-16T11:10:00+09:00", dt.date(2026, 12, 16)),
        ("Jumat, 1 Agustus 2025", dt.date(2025, 8, 1)),
        ("5 Nopember 2026", dt.date(2026, 11, 5)),
    ],
)
def test_find_dates(text: str, expected: dt.date) -> None:
    assert [d.date for d in find_dates(text)] == [expected]


@pytest.mark.parametrize("text", ["31 Februari 2026", "Desember 2026", "pukul 17.30"])
def test_find_dates_ignores_partial_or_invalid(text: str) -> None:
    assert find_dates(text) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("BPS, 5 Februari 2024", True),
        ("rilis Februari 2024", True),
        ("data tahun 2023", True),
        ("menurut BPS", False),
    ],
)
def test_has_date_mention(text: str, expected: bool) -> None:
    assert has_date_mention(text) is expected


# --- URLs -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Ya, di Jakarta sudah masuk tahun baru.", True),
        ("Di Jakarta, sudah masuk tahun baru 2027.", True),
        ("Temanmu di Medan udah tahun baruan. Jamnya 00.05 WIB.", True),
        ("Di Makassar, waktu sekarang sudah tahun 2027.", True),
        ("Tahun baru di Jakarta sudah dimulai.", True),
        ("**Sudah!** Sekarang pukul 03.00 WIB.", True),
        ("Ya. Sekarang pukul 03.00 WIB.", True),
        ("Belum, di Bandung masih pukul 23.30 WIB.", False),
        ("Belum. Setengah jam lagi sudah tahun baru.", False),
        ("Ya, di Bandung belum memasuki tahun baru.", False),
        ("Tidak, di Bandung belum ganti tahun.", False),
        ("Di Bandung masih tahun 2026.", False),
        ("Tahun baru belum tiba di Bandung.", False),
        ("Di Jakarta sekarang sudah pukul 03.00 WIB.", None),
        ("Selamat tahun baru!", None),
        ("", None),
    ],
)
def test_new_year_claim(text: str, expected: bool | None) -> None:
    assert new_year_claim(text) is expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "Sumber: https://www.bps.go.id/id/pressrelease/2024/02/05/x.html.",
            ["https://www.bps.go.id/id/pressrelease/2024/02/05/x.html"],
        ),
        ("cek di ioh.co.id.", ["https://ioh.co.id"]),
        ("lihat www.idx.co.id/id/berita", ["https://www.idx.co.id/id/berita"]),
        ("[rilis](https://bps.go.id/a)", ["https://bps.go.id/a"]),
        ("**https://bmkg.go.id**", ["https://bmkg.go.id"]),
        ("email humas@bps.go.id", []),
        ("Rp4.65 triliun", []),
        ("situs resmi", []),
    ],
)
def test_find_urls(text: str, expected: list[str]) -> None:
    assert [u.url for u in find_urls(text)] == expected


def test_find_urls_does_not_double_count_bare_domain_inside_link() -> None:
    assert [u.url for u in find_urls("https://bps.go.id/x dan bps.go.id")] == [
        "https://bps.go.id/x",
        "https://bps.go.id",
    ]


# --- math -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("x = 2 atau x = 3", [2.0, 3.0]),
        ("Penyelesaiannya x = 2 atau x = 3.", [2.0, 3.0]),
        ("x₁ = 2 dan x₂ = 3", [2.0, 3.0]),
        ("x = 2 atau 3", [2.0, 3.0]),
        ("x = -2,5 atau x = 0,5", [-2.5, 0.5]),
        ("x = −6 atau x = −1", [-6.0, -1.0]),
        ("x = 1/2 atau x = 3", [0.5, 3.0]),
        ("x = -3/4", [-0.75]),
        ("x = ±4", [4.0, -4.0]),
        ("HP = {2, 3}", [2.0, 3.0]),
        ("Himpunan penyelesaiannya {-2; 0,75}", [-2.0, 0.75]),
        ("$x_1 = 2$ dan $x_2 = 3$", [2.0, 3.0]),
        ("$x_1 = -2{,}5$ dan $x_2 = 0{,}5$", [-2.5, 0.5]),
        ("$x = \\frac{1}{2}$", [0.5]),
        ("x - 2 = 0 sehingga x = 2", [2.0]),
        ("x₁ = (5 + 1)/2 = 3 dan x₂ = (5 - 1)/2 = 2", [3.0, 2.0]),
        ("x = 6/2 = 3", [3.0]),
        ("x² - 5x + 6 = 0", []),
        ("(x - 2)(x - 3) = 0", []),
        ("luas = 22/7 x 7 x 7 = 154", []),
    ],
)
def test_find_math_values(text: str, expected: list[float]) -> None:
    assert find_math_values(text) == pytest.approx(expected)


# --- report periods -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("kuartal III 2026", ("Q3-2026", None)),
        ("triwulan ketiga 2026", ("Q3-2026", None)),
        ("Q3 2026", ("Q3-2026", None)),
        ("Juli–September 2026", ("Q3-2026", None)),
        ("sembilan bulan pertama 2026", ("9M-2026", None)),
        ("Januari-September 2026", ("9M-2026", None)),
        ("semester I 2026", ("1H-2026", None)),
        ("tahun buku 2025", ("FY-2025", None)),
        ("pertumbuhan YoY kuartal III 2026", ("Q3-2026", "YoY")),
        ("kuartal III 2026 dibanding kuartal sebelumnya", ("Q3-2026", "QoQ")),
        ("kuartal III", (None, None)),
        (None, (None, None)),
    ],
)
def test_parse_period(text: str | None, expected: tuple[str | None, str | None]) -> None:
    assert parse_period(text) == expected


# --- named sources --------------------------------------------------------------------------

PUBLISHERS = {
    "BPS": ["BPS", "Badan Pusat Statistik"],
    "BMKG": ["BMKG"],
    "Bank Indonesia": ["Bank Indonesia"],
}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Menurut BPS, ekonomi tumbuh.", ["BPS"]),
        ("Badan Pusat Statistik mencatat pertumbuhan.", ["BPS"]),
        ("Berdasarkan data Bank Indonesia tahun 2024", ["Bank Indonesia"]),
        ("Silakan cek situs resmi BMKG.", ["BMKG"]),
        ("BPS adalah lembaga statistik.", []),  # a mention, not a citation
        ("Tidak ada sumber.", []),
    ],
)
def test_find_named_sources(text: str, expected: list[str]) -> None:
    assert find_named_sources(text, PUBLISHERS) == expected
