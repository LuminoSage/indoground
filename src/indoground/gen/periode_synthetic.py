"""Generator for synthetic periode items with fictional companies.

Indonesian listed companies report cumulative figures: semester I (January-June) and nine months
(January-September). A quarter has to be derived: Q3 = 9M - 1H, Q2 = 1H - Q1. Each fictional
company gets one context document with its cumulative figures and the 2025 comparison, and the
items ask for the Q3 value, its year-on-year growth or its quarter-on-quarter change.

Every company is fictional: its name contains "Contoh" or "Uji" and ends in "(fiktif)", and every
context document is marked `synthetic: true`. Figures are in miliar rupiah and chosen so that
they are written exactly in miliar (one decimal) or triliun (two decimals).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from fractions import Fraction

from indoground.gen.common import GENERATED_ON, generated_id, id_decimal
from indoground.schema import ContextDoc, Distractor, Item, NumberGold, Provenance

GENERATOR = "indoground.gen.periode_synthetic"
CATEGORY = "periode"
MILIAR = 10**9
AS_OF = dt.date(2026, 9, 30)
PUBLISHER = "Data uji IndoGround (fiktif)"
NOTES = "Fictional company for period reasoning."

PERIOD_PHRASES = {
    "Q1-2026": "kuartal I 2026 (Januari–Maret)",
    "1H-2026": "semester I 2026 (Januari–Juni)",
    "9M-2026": "sembilan bulan pertama 2026 (Januari–September)",
    "Q3-2025": "kuartal III 2025 (Juli–September)",
    "1H-2025": "semester I 2025 (Januari–Juni)",
    "9M-2025": "sembilan bulan pertama 2025 (Januari–September)",
}


@dataclass(frozen=True)
class Company:
    slug: str
    name: str
    metric: str  # "pendapatan" or "laba bersih"
    published: dt.date
    figures: dict[str, Fraction]  # period code -> miliar rupiah
    questions: tuple[tuple[str, str], ...]  # (kind, template id)

    def figure(self, period: str) -> Fraction:
        return self.figures[period]

    @property
    def q3_2026(self) -> Fraction:
        return self.figure("9M-2026") - self.figure("1H-2026")

    @property
    def q2_2026(self) -> Fraction:
        return self.figure("1H-2026") - self.figure("Q1-2026")

    @property
    def q3_2025(self) -> Fraction:
        if "Q3-2025" in self.figures:
            return self.figure("Q3-2025")
        return self.figure("9M-2025") - self.figure("1H-2025")

    @property
    def base_is_derived(self) -> bool:
        return "Q3-2025" not in self.figures


def M(value: str) -> Fraction:  # noqa: N802 - miliar rupiah, short for readable tables
    return Fraction(value)


COMPANIES: tuple[Company, ...] = (
    Company(
        "arunika",
        "PT Arunika Contoh Digital Tbk (fiktif)",
        "pendapatan",
        dt.date(2026, 10, 28),
        {
            "Q1-2026": M("2100"),
            "1H-2026": M("4380"),
            "9M-2026": M("6900"),
            "1H-2025": M("3900"),
            "9M-2025": M("6060"),
        },
        (("quarter", "QF"), ("yoy", "YF"), ("qoq", "QQF")),
    ),
    Company(
        "bumi",
        "PT Bumi Uji Sejahtera Tbk (fiktif)",
        "laba bersih",
        dt.date(2026, 10, 29),
        {
            "Q1-2026": M("210.4"),
            "1H-2026": M("455"),
            "9M-2026": M("690.5"),
            "Q3-2025": M("198"),
            "9M-2025": M("601.2"),
        },
        (("quarter", "QC"), ("yoy", "YC"), ("qoq", "QQS")),
    ),
    Company(
        "cakrawala",
        "PT Cakrawala Contoh Telekomunikasi Tbk (fiktif)",
        "pendapatan",
        dt.date(2026, 10, 30),
        {
            "Q1-2026": M("480.6"),
            "1H-2026": M("980.5"),
            "9M-2026": M("1520"),
            "1H-2025": M("905"),
            "9M-2025": M("1390"),
        },
        (("quarter", "QF2"), ("yoy", "YF"), ("qoq", "QQF")),
    ),
    Company(
        "dirgantara",
        "PT Dirgantara Uji Logistik Tbk (fiktif)",
        "pendapatan",
        dt.date(2026, 10, 27),
        {
            "Q1-2026": M("3250"),
            "1H-2026": M("6420"),
            "9M-2026": M("9870"),
            "Q3-2025": M("3000"),
            "9M-2025": M("8850"),
        },
        (("quarter", "QF"), ("yoy", "YC"), ("qoq", "QQF")),
    ),
    Company(
        "embun",
        "PT Embun Contoh Pangan Tbk (fiktif)",
        "laba bersih",
        dt.date(2026, 10, 31),
        {
            "Q1-2026": M("152.3"),
            "1H-2026": M("301.1"),
            "9M-2026": M("430.4"),
            "1H-2025": M("280"),
            "9M-2025": M("436.8"),
        },
        (("quarter", "QF2"), ("yoy", "YF"), ("qoq", "QQS")),
    ),
    Company(
        "fajar",
        "PT Fajar Uji Energi Tbk (fiktif)",
        "pendapatan",
        dt.date(2026, 10, 26),
        {
            "Q1-2026": M("11250"),
            "1H-2026": M("23100"),
            "9M-2026": M("35640"),
            "Q3-2025": M("11400"),
            "9M-2025": M("33000"),
        },
        (("quarter", "QC"), ("yoy", "YF"), ("qoq", "QQF")),
    ),
    Company(
        "gemilang",
        "PT Gemilang Contoh Ritel Tbk (fiktif)",
        "pendapatan",
        dt.date(2026, 10, 29),
        {
            "Q1-2026": M("780"),
            "1H-2026": M("1610"),
            "9M-2026": M("2480"),
            "1H-2025": M("1500"),
            "9M-2025": M("2290"),
        },
        (("quarter", "QF"), ("yoy", "YC")),
    ),
)

TEMPLATES = {
    "QF": ("Berapa {metric} {company} pada kuartal III 2026 saja (Juli–September 2026)?", "formal"),
    "QF2": (
        "Mohon hitung {metric} {company} untuk kuartal III 2026 (Juli–September) berdasarkan "
        "ringkasan kinerjanya.",
        "formal",
    ),
    "QC": (
        "{company} dapet {metric} berapa di Q3 2026? Maksudku khusus Juli sampai September aja.",
        "casual",
    ),
    "YF": (
        "Berapa persen pertumbuhan {metric} {company} pada kuartal III 2026 dibandingkan "
        "kuartal III 2025 (YoY)?",
        "formal",
    ),
    "YC": (
        "{Metric} {company} di kuartal III 2026 naik berapa persen dibanding kuartal yang sama "
        "tahun lalu?",
        "casual",
    ),
    "QQF": (
        "Berapa persen perubahan {metric} {company} pada kuartal III 2026 dibandingkan "
        "kuartal II 2026 (QoQ)?",
        "formal",
    ),
    "QQS": ("Q3 2026 vs Q2 2026, {metric} {company} naik atau turun berapa persen sih?", "slang"),
}


# --- Writing amounts ------------------------------------------------------------------------


def amount_text(miliar: Fraction) -> str:
    """Rp8,40 triliun from 8400 miliar; Rp539,5 miliar; Rp455 miliar. Never rounds."""
    if miliar >= 1000:
        return f"Rp{id_decimal(miliar / 1000, 2)} triliun"
    places = 0 if miliar.denominator == 1 else 1
    return f"Rp{id_decimal(miliar, places)} miliar"


def scale_of(miliar: Fraction) -> str:
    return "triliun" if miliar >= 1000 else "miliar"


def context_text(company: Company) -> str:
    metric = company.metric
    sentences = [f"{company.name} menyampaikan ringkasan kinerja keuangan interim 2026."]
    for period in ("Q1-2026", "1H-2026", "9M-2026"):
        sentences.append(
            f"{metric.capitalize()} {PERIOD_PHRASES[period]} tercatat "
            f"{amount_text(company.figure(period))}."
        )
    comparisons = [p for p in ("1H-2025", "Q3-2025", "9M-2025") if p in company.figures]
    for position, period in enumerate(comparisons):
        lead = f"Sebagai pembanding, {metric}" if position == 0 else metric.capitalize()
        sentences.append(
            f"{lead} {PERIOD_PHRASES[period]} sebesar {amount_text(company.figure(period))}."
        )
    return " ".join(sentences)


# --- Items ----------------------------------------------------------------------------------


def _growth(new: Fraction, old: Fraction) -> float:
    return round(float((new / old - 1) * 100), 4)


def _gold(company: Company, kind: str) -> tuple[NumberGold, list[str], int]:
    q3 = company.q3_2026
    if kind == "quarter":
        scale_error = (
            (q3 * 1000, "salah skala: miliar ditulis sebagai triliun")
            if q3 < 1000
            else (q3 / 1000, "salah skala: triliun ditulis sebagai miliar")
        )
        distractors = [
            (company.figure("9M-2026"), "9M-2026, kumulatif Januari–September"),
            (company.figure("1H-2026"), "1H-2026, semester I"),
            scale_error,
        ]
        scales = {scale_of(v) for v in company.figures.values()}
        tags = ["quarter_vs_ytd"] + (["scale_mix"] if len(scales) > 1 else [])
        gold = NumberGold(
            type="number",
            value=float(q3 * MILIAR),
            unit="IDR",
            period="Q3-2026",
            rel_tol=0.005,
            distractors=[
                Distractor(value=float(v * MILIAR), label=label) for v, label in distractors
            ],
        )
        return gold, tags, 3 if len(scales) > 1 else 2

    if kind == "yoy":
        value = _growth(q3, company.q3_2025)
        nine_month = _growth(company.figure("9M-2026"), company.figure("9M-2025"))
        tags = ["yoy"] + (["derived_base"] if company.base_is_derived else [])
        gold = NumberGold(
            type="number",
            value=value,
            unit="percent",
            period="Q3-2026-YoY",
            abs_tol=0.1,
            distractors=[
                Distractor(value=nine_month, label="pertumbuhan 9M-2026 YoY, bukan kuartal III")
            ],
        )
        return gold, tags, 3 if company.base_is_derived else 2

    if kind == "qoq":
        value = _growth(q3, company.q2_2026)
        gold = NumberGold(
            type="number",
            value=value,
            unit="percent",
            period="Q3-2026-QoQ",
            abs_tol=0.1,
            distractors=[
                Distractor(
                    value=_growth(q3, company.figure("Q1-2026")),
                    label="dibanding kuartal I, bukan kuartal II",
                ),
                Distractor(value=_growth(q3, company.q3_2025), label="pertumbuhan YoY, bukan QoQ"),
            ],
        )
        return gold, ["qoq"], 3

    raise ValueError(f"unknown question kind: {kind}")


def _item(index: int, company: Company, kind: str, template_id: str) -> Item:
    template, register = TEMPLATES[template_id]
    question = template.format(
        metric=company.metric, Metric=company.metric.capitalize(), company=company.name
    )
    gold, tags, difficulty = _gold(company, kind)
    if gold.value is not None and gold.unit == "percent" and gold.value < 0:
        tags.append("decline")
    doc = ContextDoc(
        doc_id=f"fiktif-{company.slug}-2026q3",
        title=f"Ringkasan kinerja keuangan interim {company.name}",
        publisher=PUBLISHER,
        published=company.published,
        text=context_text(company),
        source_url=None,
        synthetic=True,
    )
    return Item(
        id=generated_id(CATEGORY, index),
        category=CATEGORY,
        status="ready",
        question=question,
        channel="web",
        context_docs=[doc],
        gold=gold,
        checks=["numeric_match", "period_match"],
        modes=["context", "layer"],
        as_of=AS_OF,
        tags=[*tags, register],
        difficulty=difficulty,
        provenance=Provenance(
            method="synthetic",
            sources=[],
            generator=GENERATOR,
            verified_by="code",
            verified_on=GENERATED_ON,
            notes=NOTES,
        ),
    )


def generate() -> list[Item]:
    items = []
    for company in COMPANIES:
        for kind, template_id in company.questions:
            items.append(_item(len(items), company, kind, template_id))
    return items
