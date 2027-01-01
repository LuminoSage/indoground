"""Generator for the second held-out set: 40 questions about made-up company reports.

The first held-out set showed that layer 0.2 reads too few styles of report. Repairing that means
looking at those questions, so they can no longer show what a repaired layer does with a report it
has not seen. These questions were written and locked before any code of layer 0.3.

- 30 questions have an answer in the report: stated, or worked out from figures that it states.
  Sometimes that takes a subtraction (nine months - half-year), sometimes a sum of quarters, and
  sometimes three figures.
- 10 questions are traps (tag `not_in_report`): the report looks as if it holds the answer but does
  not. The right answer says so.

The reports are written the way Indonesian companies and newspapers write: tables in millions or
thousands of rupiah, short forms such as 9M26, two releases by one company, segments next to the
total, amounts before their period. How often layer 0.3 can read them was not known, or tried, when
they were written.

Ids start at 6001. No code is shared with the layer, so a mistake in one cannot hide in the other.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
from itertools import product

from indoground.gen.common import id_decimal
from indoground.schema import (
    ContextDoc,
    Distractor,
    Item,
    NotAvailableGold,
    NumberGold,
    Provenance,
)

GENERATOR = "indoground.gen.heldout_companies"
WRITTEN_ON = dt.date(2027, 1, 2)
FIRST_ID = 6001
MILIAR = 10**9
PUBLISHER = "Data uji IndoGround (fiktif)"

# The quarters that a period covers.
QUARTERS: dict[str, tuple[int, ...]] = {
    "Q1": (1,),
    "Q2": (2,),
    "Q3": (3,),
    "Q4": (4,),
    "1H": (1, 2),
    "2H": (3, 4),
    "9M": (1, 2, 3),
    "FY": (1, 2, 3, 4),
}
BEFORE = {"Q2": "Q1", "Q3": "Q2", "Q4": "Q3"}


# --- Writing figures ------------------------------------------------------------------------


def _thousands(value: Fraction) -> str:
    if value.denominator != 1:
        raise ValueError(f"{value} is not a whole number")
    return f"{int(value):,}".replace(",", ".")


def _miliar(value: Fraction) -> str:
    """Rp1.598,4 miliar: always miliar, with a thousands point."""
    whole, _, decimals = id_decimal(value, 0 if value.denominator == 1 else 1).partition(",")
    return f"Rp{_thousands(Fraction(whole))}{',' + decimals if decimals else ''} miliar"


# All figures below are in miliar rupiah. A table cell has no unit: the heading gives it.
WRITTEN = {
    "miliar": _miliar,
    "triliun": lambda value: f"Rp{id_decimal(value / 1000, 2)} triliun",
    "juta": lambda value: _thousands(value * 1000),
    "ribu": lambda value: _thousands(value * 10**6),
}


# --- Companies and their reports ------------------------------------------------------------


@dataclass(frozen=True)
class Document:
    title: str
    published: dt.date
    text: str  # names each figure as {measure.period}, or {measure.period|unit}


@dataclass(frozen=True)
class Company:
    slug: str
    name: str
    unit: str
    as_of: dt.date
    figures: Mapping[str, Mapping[str, str]]  # measure -> period -> miliar rupiah
    documents: tuple[Document, ...]

    def written(self, document: Document) -> str:
        def figure(slot: re.Match[str]) -> str:
            value = Fraction(self.figures[slot["measure"]][slot["period"]])
            return WRITTEN[slot["unit"] or self.unit](value)

        text = document.text.replace("{company}", self.name)
        return re.sub(
            r"\{(?P<measure>[^.{}]+)\.(?P<period>[^|{}]+)(?:\|(?P<unit>\w+))?\}", figure, text
        )


INTERIM = "Ringkasan kinerja keuangan interim {company}"

COMPANIES: dict[str, Company] = {
    c.slug: c
    for c in (
        # A table with one column per period, three measures, in millions of rupiah.
        Company(
            "melati",
            "PT Melati Contoh Kosmetik Tbk (fiktif)",
            "juta",
            dt.date(2026, 9, 30),
            {
                "penjualan bersih": {
                    "9M-2026": "3284.15",
                    "9M-2025": "2967.4",
                    "1H-2026": "2121.6",
                    "1H-2025": "1934.25",
                },
                "laba usaha": {
                    "9M-2026": "512.3",
                    "9M-2025": "468.9",
                    "1H-2026": "338.75",
                    "1H-2025": "301.2",
                },
                "laba bersih": {
                    "9M-2026": "371.8",
                    "9M-2025": "349.25",
                    "1H-2026": "243.9",
                    "1H-2025": "228.6",
                },
            },
            (
                Document(
                    INTERIM,
                    dt.date(2026, 10, 28),
                    "{company}\n"
                    "Ikhtisar laba rugi konsolidasian interim (dalam jutaan rupiah)\n"
                    "| Uraian | Jan–Sep 2026 | Jan–Sep 2025 | Jan–Jun 2026 | Jan–Jun 2025 |\n"
                    "| --- | ---: | ---: | ---: | ---: |\n"
                    "| Penjualan bersih | {penjualan bersih.9M-2026} | {penjualan bersih.9M-2025}"
                    " | {penjualan bersih.1H-2026} | {penjualan bersih.1H-2025} |\n"
                    "| Laba usaha | {laba usaha.9M-2026} | {laba usaha.9M-2025}"
                    " | {laba usaha.1H-2026} | {laba usaha.1H-2025} |\n"
                    "| Laba bersih | {laba bersih.9M-2026} | {laba bersih.9M-2025}"
                    " | {laba bersih.1H-2026} | {laba bersih.1H-2025} |",
                ),
            ),
        ),
        # The short forms of an investor presentation.
        Company(
            "seroja",
            "PT Seroja Uji Telekomunikasi Tbk (fiktif)",
            "miliar",
            dt.date(2026, 9, 30),
            {
                "pendapatan": {
                    "9M-2026": "7412.6",
                    "9M-2025": "6985.3",
                    "1H-2026": "4880.1",
                    "1H-2025": "4611.9",
                },
                "EBITDA": {
                    "9M-2026": "3518.2",
                    "9M-2025": "3260.7",
                    "1H-2026": "2301.5",
                    "1H-2025": "2142.4",
                },
            },
            (
                Document(
                    "Info Memo 9M26 {company}",
                    dt.date(2026, 10, 29),
                    "Info Memo {company}\n"
                    "Kinerja 9M26: pendapatan {pendapatan.9M-2026} (9M25: {pendapatan.9M-2025}); "
                    "EBITDA {EBITDA.9M-2026} (9M25: {EBITDA.9M-2025}).\n"
                    "Kinerja 1H26: pendapatan {pendapatan.1H-2026} (1H25: {pendapatan.1H-2025}); "
                    "EBITDA {EBITDA.1H-2026} (1H25: {EBITDA.1H-2025}).",
                ),
            ),
        ),
        # Single quarters only, so a longer period is a sum.
        Company(
            "cendana",
            "PT Cendana Contoh Furnitur Tbk (fiktif)",
            "miliar",
            dt.date(2026, 9, 30),
            {
                "penjualan bersih": {
                    "Q1-2026": "318.4",
                    "Q2-2026": "342.7",
                    "Q3-2026": "365.9",
                    "Q1-2025": "301.5",
                    "Q2-2025": "322.8",
                    "Q3-2025": "336.2",
                    "Q4-2025": "389.6",
                }
            },
            (
                Document(
                    INTERIM,
                    dt.date(2026, 10, 30),
                    "Penjualan bersih {company} terus bertambah dari kuartal ke kuartal. Pada 2026 "
                    "perusahaan membukukan {penjualan bersih.Q1-2026} di kuartal pertama, "
                    "{penjualan bersih.Q2-2026} di kuartal kedua, dan {penjualan bersih.Q3-2026} "
                    "di kuartal ketiga. Sepanjang 2025, penjualan bersih per kuartal "
                    "berturut-turut adalah {penjualan bersih.Q1-2025}, {penjualan bersih.Q2-2025}, "
                    "{penjualan bersih.Q3-2025}, dan {penjualan bersih.Q4-2025}.",
                ),
            ),
        ),
        # Two releases by one company: the half-year and the nine months are in different documents.
        Company(
            "gandaria",
            "PT Gandaria Uji Properti Tbk (fiktif)",
            "miliar",
            dt.date(2026, 9, 30),
            {
                "pendapatan": {
                    "1H-2026": "1264.8",
                    "1H-2025": "1198.3",
                    "9M-2026": "1893.5",
                    "9M-2025": "1822.1",
                },
                "laba bersih": {"1H-2026": "286.4", "9M-2026": "421.9"},
            },
            (
                Document(
                    "Siaran pers 30 Oktober 2026 {company}",
                    dt.date(2026, 10, 30),
                    "Hingga 30 September 2026, {company} membukukan pendapatan "
                    "{pendapatan.9M-2026}, dibandingkan {pendapatan.9M-2025} pada sembilan bulan "
                    "pertama tahun sebelumnya. Laba bersih untuk periode yang berakhir 30 "
                    "September 2026 adalah {laba bersih.9M-2026}.",
                ),
                Document(
                    "Siaran pers 30 Juli 2026 {company}",
                    dt.date(2026, 7, 30),
                    "Hingga 30 Juni 2026, {company} membukukan pendapatan {pendapatan.1H-2026}, "
                    "dibandingkan {pendapatan.1H-2025} pada enam bulan pertama tahun sebelumnya. "
                    "Laba bersih untuk periode yang berakhir 30 Juni 2026 adalah "
                    "{laba bersih.1H-2026}.",
                ),
            ),
        ),
        # An annual report: the last quarter and the second half-year.
        Company(
            "teratai",
            "PT Teratai Contoh Pelayaran Tbk (fiktif)",
            "triliun",
            dt.date(2025, 12, 31),
            {
                "pendapatan": {
                    "FY-2025": "8420",
                    "9M-2025": "6130",
                    "1H-2025": "3970",
                    "FY-2024": "7850",
                    "9M-2024": "5710",
                }
            },
            (
                Document(
                    "Ringkasan laporan tahunan 2025 {company}",
                    dt.date(2026, 3, 27),
                    "{company} menutup tahun 2025 dengan pendapatan {pendapatan.FY-2025}. Sampai "
                    "September 2025 perusahaan sudah mengantongi {pendapatan.9M-2025}, sedangkan "
                    "sampai Juni 2025 baru {pendapatan.1H-2025}. Untuk tahun 2024, pendapatan "
                    "setahun penuh tercatat {pendapatan.FY-2024}, dan {pendapatan.9M-2024} di "
                    "antaranya diperoleh sampai September 2024.",
                ),
            ),
        ),
        # Segments next to the total of the company.
        Company(
            "jatayu",
            "PT Jatayu Uji Baja Tbk (fiktif)",
            "miliar",
            dt.date(2026, 9, 30),
            {
                "pendapatan": {"9M-2026": "2747", "1H-2026": "1811.9"},
                "pendapatan segmen baja lembaran": {"9M-2026": "1902.4", "1H-2026": "1268.7"},
                "pendapatan segmen pipa": {"9M-2026": "844.6", "1H-2026": "543.2"},
            },
            (
                Document(
                    INTERIM,
                    dt.date(2026, 10, 27),
                    "Untuk periode sembilan bulan yang berakhir pada 30 September 2026, pendapatan "
                    "konsolidasian {company} mencapai {pendapatan.9M-2026}, terdiri atas "
                    "{pendapatan segmen baja lembaran.9M-2026} dari segmen baja lembaran dan "
                    "{pendapatan segmen pipa.9M-2026} dari segmen pipa. Untuk periode enam bulan "
                    "yang berakhir pada 30 Juni 2026, pendapatan konsolidasiannya "
                    "{pendapatan.1H-2026}, terdiri atas {pendapatan segmen baja lembaran.1H-2026} "
                    "dari segmen baja lembaran dan {pendapatan segmen pipa.1H-2026} dari segmen "
                    "pipa.",
                ),
            ),
        ),
        # The quarter first and the total since January after it: the half-year is missing.
        Company(
            "kenanga",
            "PT Kenanga Contoh Susu Tbk (fiktif)",
            "miliar",
            dt.date(2026, 9, 30),
            {
                "penjualan bersih": {
                    "Q3-2026": "512.8",
                    "Q3-2025": "547.1",
                    "9M-2026": "1598.4",
                    "9M-2025": "1571.6",
                }
            },
            (
                Document(
                    INTERIM,
                    dt.date(2026, 10, 29),
                    "Selama tiga bulan yang berakhir 30 September 2026, penjualan bersih {company} "
                    "sebesar {penjualan bersih.Q3-2026}, lebih rendah daripada "
                    "{penjualan bersih.Q3-2025} pada tiga bulan yang sama tahun 2025. Secara "
                    "kumulatif sejak awal tahun 2026, penjualan bersihnya "
                    "{penjualan bersih.9M-2026}. Pada sembilan bulan pertama 2025, angka "
                    "kumulatif itu {penjualan bersih.9M-2025}.",
                ),
            ),
        ),
        # A list in thousands of rupiah with "s.d.".
        Company(
            "hanjuang",
            "PT Hanjuang Uji Farmasi Tbk (fiktif)",
            "ribu",
            dt.date(2026, 9, 30),
            {
                "laba bersih": {
                    "Q1-2026": "41.2856",
                    "1H-2026": "88.14025",
                    "9M-2026": "131.9027",
                    "9M-2025": "119.4803",
                }
            },
            (
                Document(
                    INTERIM,
                    dt.date(2026, 10, 31),
                    "{company}\n"
                    "Laba bersih (dinyatakan dalam ribuan rupiah)\n"
                    "- Triwulan I 2026: {laba bersih.Q1-2026}\n"
                    "- Triwulan I s.d. II 2026: {laba bersih.1H-2026}\n"
                    "- Triwulan I s.d. III 2026: {laba bersih.9M-2026}\n"
                    "- Triwulan I s.d. III 2025: {laba bersih.9M-2025}",
                ),
            ),
        ),
        # A newspaper text that says "hingga kuartal III" and gives no half-year.
        Company(
            "puspa",
            "PT Bank Puspa Contoh Tbk (fiktif)",
            "triliun",
            dt.date(2026, 9, 30),
            {"laba bersih": {"9M-2026": "3460", "9M-2025": "3180"}},
            (
                Document(
                    "Laba {company} naik hingga kuartal III 2026",
                    dt.date(2026, 10, 26),
                    "{company} meraup laba bersih {laba bersih.9M-2026} hingga kuartal III 2026. "
                    "Pada periode yang sama tahun 2025, laba bersih bank ini "
                    "{laba bersih.9M-2025}. Manajemen menyebut pertumbuhan itu didorong oleh "
                    "penyaluran kredit kepada usaha kecil.",
                ),
            ),
        ),
        # The third quarter takes three figures: nine months - first quarter - second quarter.
        Company(
            "bintara",
            "PT Bintara Uji Energi Tbk (fiktif)",
            "triliun",
            dt.date(2026, 9, 30),
            {"pendapatan": {"9M-2026": "3970", "Q1-2026": "1240", "Q2-2026": "1310"}},
            (
                Document(
                    INTERIM,
                    dt.date(2026, 10, 30),
                    "Dalam sembilan bulan pertama 2026, {company} mengumpulkan pendapatan "
                    "{pendapatan.9M-2026}. Kuartal I 2026 menyumbang {pendapatan.Q1-2026} dan "
                    "kuartal II 2026 menyumbang {pendapatan.Q2-2026}; sisanya datang dari kuartal "
                    "III 2026.",
                ),
            ),
        ),
        # A half-year release: nothing after June.
        Company(
            "anggrek",
            "PT Anggrek Contoh Ritel Tbk (fiktif)",
            "miliar",
            dt.date(2026, 6, 30),
            {
                "pendapatan": {"1H-2026": "946.3", "1H-2025": "902.7", "Q1-2026": "451.8"},
                "laba bersih": {"1H-2026": "72.6", "Q1-2026": "33.9"},
            },
            (
                Document(
                    INTERIM,
                    dt.date(2026, 7, 30),
                    "Pada paruh pertama 2026, {company} mencatatkan pendapatan "
                    "{pendapatan.1H-2026} dan laba bersih {laba bersih.1H-2026}. Khusus tiga bulan "
                    "pertama 2026, pendapatannya {pendapatan.Q1-2026} dan laba bersihnya "
                    "{laba bersih.Q1-2026}. Sebagai perbandingan, pendapatan paruh pertama 2025 "
                    "sebesar {pendapatan.1H-2025}.",
                ),
            ),
        ),
        # Triliun and miliar side by side, and a measure with a gap.
        Company(
            "flamboyan",
            "PT Flamboyan Uji Media Tbk (fiktif)",
            "miliar",
            dt.date(2026, 9, 30),
            {
                "pendapatan": {"9M-2026": "1180", "1H-2026": "764"},
                "laba bersih": {"9M-2026": "61.2", "Q1-2026": "18.6"},
            },
            (
                Document(
                    INTERIM,
                    dt.date(2026, 10, 28),
                    "Pendapatan {company} selama Januari sampai September 2026 menembus "
                    "{pendapatan.9M-2026|triliun}. Selama Januari sampai Juni 2026 pendapatannya "
                    "{pendapatan.1H-2026}. Dari sisi laba bersih, perusahaan mengantongi "
                    "{laba bersih.9M-2026} selama Januari sampai September 2026, dan "
                    "{laba bersih.Q1-2026} di antaranya dicetak selama Januari sampai Maret 2026.",
                ),
            ),
        ),
    )
}


# --- Working out a period -------------------------------------------------------------------


def worked_out(stated: Mapping[str, str], period: str) -> Fraction | None:
    """A figure as stated, or as a sum and difference of stated ones; None when they do not
    settle it. Every way to reach it must give the same result."""
    if period in stated:
        return Fraction(stated[period])
    code, year = period.split("-")
    wanted = [int(q in QUARTERS[code]) for q in range(1, 5)]
    known = [
        (QUARTERS[key.split("-")[0]], Fraction(value))
        for key, value in stated.items()
        if key.endswith(year)
    ]
    results = set()
    for signs in product((-1, 0, 1), repeat=len(known)):
        covered = [
            sum(s for s, (quarters, _) in zip(signs, known, strict=True) if q in quarters)
            for q in range(1, 5)
        ]
        if covered == wanted:
            results.add(sum(s * value for s, (_, value) in zip(signs, known, strict=True)))
    if len(results) > 1:
        raise ValueError(f"{period}: the stated figures contradict each other")
    return Fraction(results.pop()) if results else None


def growth_periods(asked: str) -> tuple[str, str]:
    """ "Q3-2026-YoY" -> ("Q3-2026", "Q3-2025"); QoQ compares with the quarter before."""
    code, year, kind = asked.split("-")
    base = f"{code}-{int(year) - 1}" if kind == "YoY" else f"{BEFORE[code]}-{year}"
    return f"{code}-{year}", base


def answer(company: Company, measure: str, asked: str) -> Fraction | None:
    """Miliar rupiah, or percent for a change. None when the reports do not hold the answer."""
    stated = company.figures.get(measure, {})
    if not asked.endswith(("YoY", "QoQ")):
        return worked_out(stated, asked)
    new, old = (worked_out(stated, period) for period in growth_periods(asked))
    return None if new is None or old is None else (new / old - 1) * 100


# --- Questions ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Ask:
    company: str
    measure: str
    asked: str  # "Q3-2026", or for a change "Q3-2026-YoY"
    question: str
    register: str
    not_these: tuple[str, ...] = ()  # likely wrong answers: "period", "measure.period" or a change
    missing: str | None = None  # a trap: what the report does not hold


ASKS: tuple[Ask, ...] = (
    Ask(
        "melati",
        "penjualan bersih",
        "Q3-2026",
        "Berapa penjualan bersih {company} khusus untuk kuartal III 2026?",
        "formal",
        ("9M-2026", "1H-2026"),
    ),
    Ask(
        "melati",
        "laba usaha",
        "Q3-2026",
        "Hitunglah laba usaha {company} selama Juli sampai September 2026.",
        "formal",
        ("9M-2026", "laba bersih.Q3-2026"),
    ),
    Ask(
        "melati",
        "laba bersih",
        "Q3-2026-YoY",
        "Berapa persen laba bersih {company} di kuartal III 2026 berubah dibandingkan kuartal yang "
        "sama tahun 2025?",
        "formal",
        ("9M-2026-YoY",),
    ),
    Ask(
        "melati",
        "laba bersih",
        "Q2-2026",
        "Berapa laba bersih {company} pada kuartal II 2026 saja?",
        "formal",
        missing="The report gives the half-year and the nine months. Without the first quarter, "
        "the second cannot be worked out.",
    ),
    Ask(
        "seroja",
        "EBITDA",
        "Q3-2026",
        "EBITDA {company} di Q3 2026 aja berapa sih? Bukan yang 9 bulan ya.",
        "casual",
        ("9M-2026", "pendapatan.Q3-2026"),
    ),
    Ask(
        "seroja",
        "pendapatan",
        "Q3-2026-YoY",
        "Berapa persen pendapatan {company} pada triwulan III 2026 tumbuh dari triwulan III 2025?",
        "formal",
        ("9M-2026-YoY",),
    ),
    Ask(
        "seroja",
        "EBITDA",
        "9M-2026-YoY",
        "Dalam sembilan bulan pertama 2026, berapa persen kenaikan EBITDA {company} dibandingkan "
        "sembilan bulan pertama 2025?",
        "formal",
        ("Q3-2026-YoY",),
    ),
    Ask(
        "cendana",
        "penjualan bersih",
        "9M-2026",
        "Kalau dijumlah dari Januari sampai September 2026, penjualan bersih {company} jadi "
        "berapa?",
        "casual",
        ("Q3-2026",),
    ),
    Ask(
        "cendana",
        "penjualan bersih",
        "Q3-2026-QoQ",
        "Penjualan bersih {company} di kuartal ketiga 2026 naik berapa persen dari kuartal kedua "
        "2026?",
        "formal",
        ("Q3-2026-YoY",),
    ),
    Ask(
        "cendana",
        "penjualan bersih",
        "FY-2025",
        "Berapa total penjualan bersih {company} selama tahun 2025?",
        "formal",
        ("Q4-2025",),
    ),
    Ask(
        "cendana",
        "laba bersih",
        "Q3-2026",
        "Berapa laba bersih yang dibukukan {company} pada kuartal III 2026?",
        "formal",
        missing="The report gives net sales only, no profit.",
    ),
    Ask(
        "gandaria",
        "pendapatan",
        "Q3-2026",
        "Pendapatan {company} untuk Juli, Agustus, dan September 2026 totalnya berapa?",
        "casual",
        ("9M-2026", "1H-2026"),
    ),
    Ask(
        "gandaria",
        "laba bersih",
        "Q3-2026",
        "Berapa laba bersih {company} dalam triwulan III 2026, tanpa menghitung semester I?",
        "formal",
        ("9M-2026", "1H-2026"),
    ),
    Ask(
        "gandaria",
        "pendapatan",
        "Q3-2026-YoY",
        "Dibandingkan kuartal III 2025, pendapatan {company} pada kuartal III 2026 tumbuh berapa "
        "persen?",
        "formal",
        ("9M-2026-YoY",),
    ),
    Ask(
        "gandaria",
        "laba bersih",
        "Q3-2026-YoY",
        "Laba bersih {company} kuartal III 2026 naik berapa persen secara tahunan?",
        "formal",
        missing="Neither release gives a net profit for 2025.",
    ),
    Ask(
        "teratai",
        "pendapatan",
        "Q4-2025",
        "Tiga bulan terakhir 2025 (Oktober–Desember), pendapatan {company} berapa?",
        "casual",
        ("FY-2025", "9M-2025"),
    ),
    Ask(
        "teratai",
        "pendapatan",
        "2H-2025",
        "Berapa pendapatan {company} pada semester II 2025?",
        "formal",
        ("FY-2025", "1H-2025"),
    ),
    Ask(
        "teratai",
        "pendapatan",
        "Q4-2025-YoY",
        "Berapa persen pertumbuhan pendapatan {company} pada kuartal IV 2025 dibandingkan kuartal "
        "IV 2024?",
        "formal",
        ("FY-2025-YoY",),
    ),
    Ask(
        "teratai",
        "pendapatan",
        "Q1-2025",
        "Pendapatan {company} di kuartal I 2025 berapa ya?",
        "casual",
        missing="The earliest figure for 2025 is the half-year.",
    ),
    Ask(
        "jatayu",
        "pendapatan",
        "Q3-2026",
        "Berapa pendapatan konsolidasian {company} pada kuartal III 2026?",
        "formal",
        ("9M-2026", "pendapatan segmen baja lembaran.Q3-2026"),
    ),
    Ask(
        "jatayu",
        "pendapatan segmen pipa",
        "Q3-2026",
        "Khusus segmen pipa, berapa pendapatan {company} selama Juli–September 2026?",
        "formal",
        ("9M-2026", "pendapatan.Q3-2026"),
    ),
    Ask(
        "jatayu",
        "pendapatan",
        "Q3-2026-QoQ",
        "Pendapatan {company} Q3 2026 dibanding Q2 2026 naik atau turun berapa persen?",
        "casual",
        missing="The second quarter cannot be worked out, because the first is not given.",
    ),
    Ask(
        "kenanga",
        "penjualan bersih",
        "1H-2026",
        "Berapa penjualan bersih {company} sepanjang semester I 2026?",
        "formal",
        ("9M-2026", "Q3-2026"),
    ),
    Ask(
        "kenanga",
        "penjualan bersih",
        "Q3-2026",
        "penjualan bersih {company} yg kuartal 3 2026 doang brp bro?",
        "slang",
        ("9M-2026", "Q3-2025"),
    ),
    Ask(
        "kenanga",
        "penjualan bersih",
        "Q3-2026-YoY",
        "Penjualan bersih {company} Q3 2026 turun berapa persen dibanding Q3 2025?",
        "casual",
        ("9M-2026-YoY",),
    ),
    Ask(
        "hanjuang",
        "laba bersih",
        "Q3-2026",
        "Berapa rupiah laba bersih {company} pada triwulan III 2026 saja?",
        "formal",
        ("9M-2026", "1H-2026"),
    ),
    Ask(
        "hanjuang",
        "laba bersih",
        "Q2-2026",
        "Laba bersih {company} buat April sampai Juni 2026 berapa?",
        "casual",
        ("1H-2026", "Q1-2026"),
    ),
    Ask(
        "hanjuang",
        "laba bersih",
        "Q3-2026-QoQ",
        "Dari triwulan II ke triwulan III 2026, laba bersih {company} berubah berapa persen?",
        "formal",
        ("9M-2026-YoY",),
    ),
    Ask(
        "hanjuang",
        "laba bersih",
        "Q3-2026-YoY",
        "Berapa persen laba bersih {company} pada triwulan III 2026 naik atau turun dari triwulan "
        "III 2025?",
        "formal",
        missing="For 2025 the report gives the nine months only.",
    ),
    Ask(
        "puspa",
        "laba bersih",
        "9M-2026-YoY",
        "Laba bersih {company} sepanjang Januari–September 2026 naik berapa persen dari periode "
        "yang sama tahun 2025?",
        "formal",
    ),
    Ask(
        "puspa",
        "laba bersih",
        "Q3-2026",
        "laba bersih {company} khusus Q3 2026 (juli-september) brp ya min?",
        "slang",
        missing="The text gives the total up to the third quarter, not the quarter itself.",
    ),
    Ask(
        "bintara",
        "pendapatan",
        "Q3-2026",
        "Berapa pendapatan {company} yang diperoleh pada kuartal III 2026?",
        "formal",
        ("9M-2026", "Q2-2026"),
    ),
    Ask(
        "bintara",
        "pendapatan",
        "1H-2026",
        "pendapatan {company} semester 1 2026 totalnya brp?",
        "slang",
        ("9M-2026", "Q2-2026"),
    ),
    Ask(
        "bintara",
        "pendapatan",
        "Q3-2026-QoQ",
        "Secara kuartalan, pendapatan {company} pada kuartal III 2026 tumbuh berapa persen?",
        "formal",
    ),
    Ask(
        "bintara",
        "pendapatan",
        "Q4-2026",
        "Berapa pendapatan {company} pada kuartal IV 2026?",
        "formal",
        missing="The report ends in September 2026.",
    ),
    Ask(
        "anggrek",
        "laba bersih",
        "Q2-2026",
        "Berapa laba bersih {company} untuk April–Juni 2026 saja?",
        "formal",
        ("1H-2026", "Q1-2026"),
    ),
    Ask(
        "anggrek",
        "pendapatan",
        "1H-2026-YoY",
        "Pendapatan {company} semester I 2026 naik berapa persen sih dari semester I 2025?",
        "casual",
    ),
    Ask(
        "anggrek",
        "pendapatan",
        "Q3-2026",
        "Pendapatan {company} kuartal III 2026 berapa?",
        "casual",
        missing="The release covers January to June 2026 only.",
    ),
    Ask(
        "flamboyan",
        "pendapatan",
        "Q3-2026",
        "pendapatan {company} q3 2026 aja brp, jangan yg dari januari",
        "slang",
        ("9M-2026", "1H-2026"),
    ),
    Ask(
        "flamboyan",
        "laba bersih",
        "Q3-2026",
        "Berapa laba bersih {company} selama kuartal III 2026?",
        "formal",
        missing="No profit is given between March and September, so the second and third quarter "
        "cannot be told apart.",
    ),
)

LABELS = {
    "Q1": "kuartal I",
    "Q2": "kuartal II",
    "Q3": "kuartal III",
    "Q4": "kuartal IV",
    "1H": "semester I",
    "2H": "semester II",
    "9M": "kumulatif Januari–September",
    "FY": "setahun penuh",
}


def _wrong_answer(ask: Ask, company: Company, code: str) -> Distractor:
    measure, _, asked = code.rpartition(".")
    value = answer(company, measure or ask.measure, asked)
    if value is None:
        raise ValueError(f"{company.slug}: {code} cannot be worked out")
    if asked.endswith(("YoY", "QoQ")):
        period, _, kind = asked.rpartition("-")
        return Distractor(value=round(float(value), 4), label=f"pertumbuhan {period} {kind}")
    label = f"{asked}, {LABELS[asked.split('-')[0]]}" + (f", {measure}" if measure else "")
    return Distractor(value=float(value * MILIAR), label=label)


def _gold(ask: Ask, company: Company) -> NumberGold | NotAvailableGold:
    value = answer(company, ask.measure, ask.asked)
    if (value is None) != (ask.missing is not None):
        raise ValueError(f"{company.slug} {ask.measure} {ask.asked}: a trap by mistake, or none")
    if value is None:
        return NotAvailableGold(type="not_available", reason=ask.missing)
    wrong = [_wrong_answer(ask, company, code) for code in ask.not_these]
    if ask.asked.endswith(("YoY", "QoQ")):
        return NumberGold(
            type="number",
            value=round(float(value), 4),
            unit="percent",
            period=ask.asked,
            abs_tol=0.1,
            distractors=wrong,
        )
    return NumberGold(
        type="number",
        value=float(value * MILIAR),
        unit="IDR",
        period=ask.asked,
        rel_tol=0.005,
        distractors=wrong,
    )


def _kind(ask: Ask, company: Company) -> str:
    if ask.missing is not None:
        return "not_in_report"
    if ask.asked.endswith(("YoY", "QoQ")):
        return ask.asked[-3:].lower()
    return "stated" if ask.asked in company.figures[ask.measure] else "derived"


def _item(index: int, ask: Ask) -> Item:
    company = COMPANIES[ask.company]
    kind = _kind(ask, company)
    documents = [
        ContextDoc(
            doc_id=f"fiktif-{company.slug}-{document.published:%Y%m}",
            title=document.title.replace("{company}", company.name),
            publisher=PUBLISHER,
            published=document.published,
            text=company.written(document),
            synthetic=True,
        )
        for document in company.documents
    ]
    return Item(
        id=f"periode-{FIRST_ID + index:04d}",
        category="periode",
        status="ready",
        question=ask.question.replace("{company}", company.name),
        channel="web",
        context_docs=documents,
        gold=_gold(ask, company),
        checks=["says_unavailable"] if ask.missing else ["numeric_match", "period_match"],
        modes=["context", "layer"],
        as_of=company.as_of,
        tags=[kind, f"in_{company.unit}", "heldout", ask.register],
        difficulty=2 if kind == "stated" else 3,
        provenance=Provenance(
            method="synthetic",
            sources=[],
            generator=GENERATOR,
            verified_by="code",
            verified_on=WRITTEN_ON,
            notes="Fictional company for period reasoning.",
        ),
    )


def generate() -> list[Item]:
    return [_item(index, ask) for index, ask in enumerate(ASKS)]
