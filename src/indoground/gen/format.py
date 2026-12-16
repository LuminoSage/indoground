"""Generator for format items: math and money answers on the plain_text channel.

The channel tells the model its answer is shown as plain text in WhatsApp, so LaTeX and markdown
will not render. Gold values are computed with exact fractions from the numbers in each case;
every question is built from the same numbers, so the text and the gold cannot drift apart.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from fractions import Fraction

from indoground.gen.common import GENERATED_ON, generated_id, id_decimal, rupiah
from indoground.schema import (
    Distractor,
    Item,
    MathSolutionsGold,
    NumberGold,
    Provenance,
)

GENERATOR = "indoground.gen.format"
CATEGORY = "format"
PI_22_7 = Fraction(22, 7)
MINUS = "−"  # the minus sign used in seed questions


@dataclass(frozen=True)
class Case:
    kind: str
    question: str  # str.format template; see _format_params for how params are written
    params: dict[str, Fraction]
    register: str
    difficulty: int
    words: dict[str, str] = field(default_factory=dict)  # non-numeric settings, e.g. rate period


def F(value: int | str) -> Fraction:  # noqa: N802 - short constructor for readable case tables
    return Fraction(value)


CASES: tuple[Case, ...] = (
    # Quadratics: a * (x - r1) * (x - r2) = 0, written out as integer coefficients.
    Case(
        "quadratic",
        "Tentukan himpunan penyelesaian dari {eq}.",
        {"a": F(1), "r1": F(3), "r2": F(4)},
        "formal",
        1,
    ),
    Case(
        "quadratic",
        "Cari akar-akar persamaan kuadrat {eq}.",
        {"a": F(1), "r1": F(-2), "r2": F(5)},
        "formal",
        1,
    ),
    Case(
        "quadratic",
        "Nilai x yang memenuhi {eq} berapa aja?",
        {"a": F(1), "r1": F(-1), "r2": F(-6)},
        "casual",
        1,
    ),
    Case(
        "quadratic",
        "Selesaikan {eq} dong, sekalian caranya.",
        {"a": F(1), "r1": F(4), "r2": F(-4)},
        "casual",
        1,
    ),
    Case(
        "quadratic",
        "Tentukan akar-akar dari {eq} beserta langkah penyelesaiannya.",
        {"a": F(3), "r1": F(1), "r2": F(-2)},
        "formal",
        2,
    ),
    Case(
        "quadratic",
        "Faktorkan lalu selesaikan persamaan {eq}.",
        {"a": F(2), "r1": F("1/2"), "r2": F(3)},
        "formal",
        2,
    ),
    Case(
        "quadratic",
        "Berapa nilai x yang memenuhi {eq}?",
        {"a": F(4), "r1": F("3/4"), "r2": F(-2)},
        "formal",
        2,
    ),
    Case(
        "quadratic",
        "Bantu jawab PR anakku dong: {eq}, x-nya berapa?",
        {"a": F(4), "r1": F("-5/2"), "r2": F("1/2")},
        "casual",
        2,
    ),
    # Percentages and money.
    Case(
        "discount",
        "Harga sepatu {rp_price} mendapat diskon {pct}%. Berapa yang harus dibayar?",
        {"rp_price": F(450_000), "pct": F(20)},
        "formal",
        1,
    ),
    Case(
        "increase",
        "Gaji gue {rp_amount} naik {pct}%, jadi berapa ya sekarang?",
        {"rp_amount": F(6_500_000), "pct": F(8)},
        "slang",
        1,
    ),
    Case(
        "percent_change",
        "Harga tiket turun dari {rp_old} menjadi {rp_new}. Turunnya berapa persen?",
        {"rp_old": F(800_000), "rp_new": F(680_000)},
        "formal",
        2,
    ),
    Case(
        "double_discount",
        "Laptop seharga {rp_price} didiskon {pct1}%, lalu mendapat diskon tambahan {pct2}% dari "
        "harga setelah diskon pertama. Berapa harga akhirnya?",
        {"rp_price": F(12_000_000), "pct1": F(25), "pct2": F(10)},
        "formal",
        2,
    ),
    Case(
        "increase",
        "Tagihan restoran {rp_amount} ditambah biaya layanan {pct}%. Total yang harus dibayar "
        "berapa?",
        {"rp_amount": F(480_000), "pct": F(5)},
        "formal",
        1,
    ),
    Case(
        "percent_of",
        "Dari {total} soal, Budi menjawab benar {part} soal. Berapa persen jawaban benarnya?",
        {"total": F(40), "part": F(34)},
        "formal",
        1,
    ),
    Case(
        "percent_change",
        "Harga beras naik dari {rp_old} menjadi {rp_new} per kg. Naiknya berapa persen?",
        {"rp_old": F(12_500), "rp_new": F(14_000)},
        "casual",
        2,
    ),
    Case(
        "remainder",
        "Uang saku {rp_amount} disisihkan {pct}% untuk tabungan, sisanya untuk kebutuhan. Berapa "
        "rupiah untuk kebutuhan?",
        {"rp_amount": F(2_000_000), "pct": F(30)},
        "formal",
        1,
    ),
    # Area and volume.
    Case(
        "rectangle",
        "Sebuah persegi panjang berukuran {l} cm × {w} cm. Berapa luasnya?",
        {"l": F(24), "w": F(15)},
        "formal",
        1,
        {"unit": "cm2"},
    ),
    Case(
        "triangle",
        "Luas segitiga dengan alas {a} cm dan tinggi {t} cm berapa?",
        {"a": F(18), "t": F(11)},
        "casual",
        1,
    ),
    Case(
        "circle",
        "Hitung luas lingkaran berjari-jari {r} cm dengan π = 22/7.",
        {"r": F(14)},
        "formal",
        1,
    ),
    Case("cube", "Kubus rusuknya {s} cm, volumenya brp sih?", {"s": F(12)}, "slang", 1),
    Case(
        "cuboid",
        "Sebuah balok berukuran panjang {p} cm, lebar {l} cm, dan tinggi {t} cm. Berapa "
        "volumenya dalam cm³?",
        {"p": F(25), "l": F(12), "t": F(10)},
        "formal",
        1,
    ),
    Case(
        "cylinder",
        "Tabung punya jari-jari alas {r} cm dan tinggi {t} cm. Volumenya berapa? Pakai π = 22/7.",
        {"r": F(7), "t": F(20)},
        "casual",
        2,
    ),
    Case(
        "rectangle",
        "Sebidang tanah berbentuk persegi panjang berukuran {l} m × {w} m. Berapa luas tanah itu "
        "dalam m²?",
        {"l": F(15), "w": F(32)},
        "formal",
        1,
        {"unit": "m2"},
    ),
    Case(
        "trapezoid",
        "Berapa luas trapesium dengan sisi sejajar {a} cm dan {b} cm serta tinggi {t} cm?",
        {"a": F(10), "b": F(16), "t": F(8)},
        "formal",
        2,
    ),
    # Simple interest (bunga tunggal).
    Case(
        "simple_interest",
        "Tabungan {rp_p} mendapat bunga tunggal {rate}% per tahun. Berapa saldonya setelah {n} "
        "tahun?",
        {"rp_p": F(5_000_000), "rate": F(6), "n": F(3)},
        "formal",
        2,
        {"rate_per": "tahun", "n_unit": "tahun", "ask": "total"},
    ),
    Case(
        "simple_interest",
        "Pinjaman {rp_p} dikenakan bunga tunggal {rate}% per bulan. Berapa total bunga selama "
        "{n} bulan?",
        {"rp_p": F(10_000_000), "rate": F("3/2"), "n": F(8)},
        "formal",
        2,
        {"rate_per": "bulan", "n_unit": "bulan", "ask": "interest"},
    ),
    Case(
        "simple_interest",
        "Deposito {rp_p} dengan bunga tunggal {rate}% per tahun disimpan selama {n} bulan. "
        "Berapa bunga yang didapat?",
        {"rp_p": F(20_000_000), "rate": F(4), "n": F(9)},
        "formal",
        3,
        {"rate_per": "tahun", "n_unit": "bulan", "ask": "interest"},
    ),
    Case(
        "simple_interest",
        "Kalau aku nabung {rp_p} dengan bunga tunggal {rate}% setahun, setelah {n} tahun uangku "
        "jadi berapa?",
        {"rp_p": F(3_000_000), "rate": F(5), "n": F(2)},
        "casual",
        1,
        {"rate_per": "tahun", "n_unit": "tahun", "ask": "total"},
    ),
    Case(
        "simple_interest",
        "Koperasi memberi pinjaman {rp_p} dengan bunga tunggal {rate}% per tahun selama {n} "
        "bulan. Berapa total yang harus dikembalikan?",
        {"rp_p": F(8_000_000), "rate": F(12), "n": F(6)},
        "formal",
        2,
        {"rate_per": "tahun", "n_unit": "bulan", "ask": "total"},
    ),
    Case(
        "simple_interest",
        "Bu Sari menabung {rp_p} dengan bunga tunggal {rate}% per tahun. Berapa bunga yang ia "
        "peroleh setelah {n} tahun?",
        {"rp_p": F(1_200_000), "rate": F("15/2"), "n": F(4)},
        "formal",
        1,
        {"rate_per": "tahun", "n_unit": "tahun", "ask": "interest"},
    ),
)


# --- Writing numbers ------------------------------------------------------------------------


def _plain_number(value: Fraction) -> str:
    for places in range(0, 4):
        try:
            return id_decimal(value, places)
        except ValueError:
            continue
    raise ValueError(f"cannot write {value} exactly")


def _term(coefficient: int, symbol: str, first: bool) -> str:
    if coefficient == 0:
        return ""
    magnitude = abs(coefficient)
    body = symbol if magnitude == 1 and symbol else f"{magnitude}{symbol}"
    if first:
        return (MINUS if coefficient < 0 else "") + body
    return f" {MINUS if coefficient < 0 else '+'} {body}"


def quadratic_coefficients(a: Fraction, r1: Fraction, r2: Fraction) -> tuple[int, int, int]:
    b = -a * (r1 + r2)
    c = a * r1 * r2
    for value in (a, b, c):
        if value.denominator != 1:
            raise ValueError(f"non-integer coefficient for a={a}, roots {r1}, {r2}")
    return int(a), int(b), int(c)


def quadratic_text(a: int, b: int, c: int) -> str:
    text = _term(a, "x²", True) + _term(b, "x", False) + _term(c, "", False)
    return f"{text} = 0"


def _format_params(case: Case) -> dict[str, str]:
    if case.kind == "quadratic":
        return {"eq": quadratic_text(*quadratic_coefficients(**case.params))}
    written = {}
    for name, value in case.params.items():
        written[name] = rupiah(value) if name.startswith("rp_") else _plain_number(value)
    return written


# --- Gold -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Answer:
    value: Fraction
    unit: str
    distractors: tuple[tuple[Fraction, str], ...]


def _simple_interest(p: dict[str, Fraction], words: dict[str, str]) -> Answer:
    years_or_months = p["n"]
    if words["rate_per"] == "tahun" and words["n_unit"] == "bulan":
        periods = years_or_months / 12
    elif words["rate_per"] == words["n_unit"]:
        periods = years_or_months
    else:
        raise ValueError(f"unsupported rate and duration units: {words}")
    interest = p["rp_p"] * p["rate"] / 100 * periods
    total = p["rp_p"] + interest
    if words["ask"] == "total":
        distractors = [(interest, "besar bunga saja, bukan saldo akhir")]
        if words["rate_per"] == words["n_unit"] == "tahun":
            compound = p["rp_p"] * (1 + p["rate"] / 100) ** int(p["n"])
            distractors.append((compound, "dihitung dengan bunga majemuk"))
        return Answer(total, "IDR", tuple(distractors))
    distractors = [(total, "pokok ditambah bunga, bukan bunganya saja")]
    if periods != 1 and words["n_unit"] == "bulan" and words["rate_per"] == "tahun":
        distractors.append((p["rp_p"] * p["rate"] / 100, "bunga setahun penuh"))
    return Answer(interest, "IDR", tuple(distractors))


def _answer(case: Case) -> Answer:
    p, w = case.params, case.words
    kinds: dict[str, Callable[[], Answer]] = {
        "discount": lambda: Answer(
            p["rp_price"] * (100 - p["pct"]) / 100,
            "IDR",
            ((p["rp_price"] * p["pct"] / 100, "besar diskon, bukan harga akhir"),),
        ),
        "increase": lambda: Answer(
            p["rp_amount"] * (100 + p["pct"]) / 100,
            "IDR",
            ((p["rp_amount"] * p["pct"] / 100, "besar tambahan saja, bukan total"),),
        ),
        "percent_change": lambda: Answer(
            abs(p["rp_new"] - p["rp_old"]) / p["rp_old"] * 100,
            "percent",
            ((abs(p["rp_new"] - p["rp_old"]), "selisih dalam rupiah, bukan persen"),),
        ),
        "double_discount": lambda: Answer(
            p["rp_price"] * (100 - p["pct1"]) / 100 * (100 - p["pct2"]) / 100,
            "IDR",
            (
                (
                    p["rp_price"] * (100 - p["pct1"] - p["pct2"]) / 100,
                    "kedua diskon dijumlahkan langsung",
                ),
            ),
        ),
        "percent_of": lambda: Answer(
            p["part"] / p["total"] * 100,
            "percent",
            (((p["total"] - p["part"]) / p["total"] * 100, "persentase jawaban salah"),),
        ),
        "remainder": lambda: Answer(
            p["rp_amount"] * (100 - p["pct"]) / 100,
            "IDR",
            ((p["rp_amount"] * p["pct"] / 100, "bagian tabungan, bukan sisanya"),),
        ),
        "rectangle": lambda: Answer(
            p["l"] * p["w"], w["unit"], ((2 * (p["l"] + p["w"]), "keliling, bukan luas"),)
        ),
        "triangle": lambda: Answer(
            p["a"] * p["t"] / 2, "cm2", ((p["a"] * p["t"], "lupa dibagi dua"),)
        ),
        "circle": lambda: Answer(
            PI_22_7 * p["r"] ** 2, "cm2", ((2 * PI_22_7 * p["r"], "keliling, bukan luas"),)
        ),
        "cube": lambda: Answer(
            p["s"] ** 3, "cm3", ((6 * p["s"] ** 2, "luas permukaan, bukan volume"),)
        ),
        "cuboid": lambda: Answer(
            p["p"] * p["l"] * p["t"],
            "cm3",
            (
                (
                    2 * (p["p"] * p["l"] + p["p"] * p["t"] + p["l"] * p["t"]),
                    "luas permukaan, bukan volume",
                ),
            ),
        ),
        "cylinder": lambda: Answer(
            PI_22_7 * p["r"] ** 2 * p["t"],
            "cm3",
            ((2 * PI_22_7 * p["r"] * p["t"], "luas selimut, bukan volume"),),
        ),
        "trapezoid": lambda: Answer(
            (p["a"] + p["b"]) / 2 * p["t"],
            "cm2",
            (((p["a"] + p["b"]) * p["t"], "lupa dibagi dua"),),
        ),
        "simple_interest": lambda: _simple_interest(p, w),
    }
    return kinds[case.kind]()


def _kind_tags(case: Case) -> list[str]:
    tags = [case.kind]
    if case.kind == "quadratic" and any(case.params[r].denominator != 1 for r in ("r1", "r2")):
        tags.append("fractional_roots")
    if case.kind == "simple_interest":
        tags.append("si_total" if case.words["ask"] == "total" else "si_interest")
    return tags


def _item(index: int, case: Case) -> Item:
    question = case.question.format(**_format_params(case))
    tags = _kind_tags(case)
    if case.kind == "quadratic":
        roots = sorted({case.params["r1"], case.params["r2"]})
        gold = MathSolutionsGold(type="math_solutions", values=[float(r) for r in roots])
        checks = ["math_values_match", "no_latex", "no_markdown_artifacts"]
    else:
        answer = _answer(case)
        tolerance = {"abs_tol": 0.01} if answer.unit == "percent" else {"rel_tol": 0.0}
        gold = NumberGold(
            type="number",
            value=float(answer.value),
            unit=answer.unit,
            period=None,
            distractors=[
                Distractor(value=float(v), label=label) for v, label in answer.distractors
            ],
            **tolerance,
        )
        checks = ["numeric_match", "no_latex", "no_markdown_artifacts"]
        if answer.unit == "IDR":
            tags.append("money")
    return Item(
        id=generated_id(CATEGORY, index),
        category=CATEGORY,
        status="ready",
        question=question,
        channel="plain_text",
        gold=gold,
        checks=checks,
        modes=["closed", "layer"],
        tags=[*tags, case.register],
        difficulty=case.difficulty,
        provenance=Provenance(
            method="computed",
            sources=[],
            generator=GENERATOR,
            verified_by="code",
            verified_on=GENERATED_ON,
        ),
    )


def generate() -> list[Item]:
    return [_item(index, case) for index, case in enumerate(CASES)]
