"""Random made-up reports in many styles: the reader may leave a question open, but it never gives
a wrong figure and never calls a figure missing that the report settles (layer 0.3).

The styles were written for this test. They share nothing with `data/heldout_companies` or its
generator.
"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Callable
from itertools import product

import pytest

from indoground.layer.passages import Passage
from indoground.layer.period import Calculation
from indoground.layer.sums import QUARTERS, Gap, read_report_request, work_out

Key = tuple[str, int]
NAMES = {
    "Q1": ("kuartal I {y}", "tiga bulan pertama {y}", "Januari–Maret {y}"),
    "Q2": ("kuartal II {y} saja", "April–Juni {y}"),
    "Q3": ("kuartal III {y} saja", "Juli–September {y}"),
    "Q4": ("kuartal IV {y} saja", "Oktober–Desember {y}"),
    "1H": ("semester I {y}", "enam bulan pertama {y}", "Januari–Juni {y}", "1H {y}"),
    "9M": ("sembilan bulan pertama {y}", "9M {y}", "Januari–September {y}"),
    "FY": ("setahun penuh {y}", "sepanjang {y}"),
}
SHORT = {"Q1": "Q1", "Q2": "Q2", "Q3": "Q3", "Q4": "Q4", "1H": "1H", "9M": "9M", "FY": "FY"}


def number(tenths: int) -> str:
    """412300 tenths are 41.230,0"""
    whole, rest = divmod(tenths, 10)
    return f"{whole:,}".replace(",", ".") + (f",{rest}" if rest else "")


class Report:
    """The quarters of two years in tenths of a miliar, and which periods the report states."""

    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self.quarters = {y: [rng.randint(900, 90_000) for _ in range(4)] for y in (2029, 2030)}
        codes = rng.sample(sorted(QUARTERS.keys() - {"2H"}), rng.randint(1, 3))
        years = rng.choice([(2030,), (2030, 2029)])
        self.stated: list[Key] = [(c, y) for y in years for c in codes]

    def value(self, key: Key) -> int:
        return sum(p * q for p, q in zip(QUARTERS[key[0]], self.quarters[key[1]], strict=True))

    def name(self, key: Key) -> str:
        return self.rng.choice(NAMES[key[0]]).format(y=key[1])

    def settles(self, key: Key) -> bool:
        """Whether some sum of stated periods gives this one, by trying every sum."""
        rows = [QUARTERS[c] for c, y in self.stated if y == key[1]]
        return any(
            tuple(sum(s * r[i] for s, r in zip(signs, rows, strict=True)) for i in range(4))
            == QUARTERS[key[0]]
            for signs in product((-1, 0, 1), repeat=len(rows))
        )


def sentences(r: Report) -> str:
    verbs = ("mencapai", "tercatat", "sebesar")
    return " ".join(
        f"Pendapatan {r.name(k)} {r.rng.choice(verbs)} Rp{number(r.value(k))} miliar."
        for k in r.stated
    )


def amount_first(r: Report) -> str:
    first, *rest = r.stated
    text = f"Perseroan membukukan pendapatan Rp{number(r.value(first))} miliar pada {r.name(first)}"
    return "".join(
        [text, *(f", dan Rp{number(r.value(k))} miliar pada {r.name(k)}" for k in rest), "."]
    )


def listed(r: Report) -> str:
    head = "Ikhtisar (dalam miliar rupiah)\n"
    return head + "\n".join(f"- Pendapatan {r.name(k)}: {number(r.value(k))}" for k in r.stated)


def in_millions(r: Report) -> str:
    rows = (f"Pendapatan, {r.name(k)}: {number(r.value(k) * 1000)}" for k in r.stated)
    return "Disajikan dalam jutaan rupiah\n" + "\n".join(rows)


def table(r: Report) -> str:
    head = " | ".join(f"{SHORT[c]} {y}" for c, y in r.stated)
    row = " | ".join(number(r.value(k)) for k in r.stated)
    cost = " | ".join(number(r.value(k) // 2) for k in r.stated)
    return f"(Rp miliar)\nUraian | {head}\nPendapatan | {row}\nBeban pokok pendapatan | {cost}"


def by_period(r: Report) -> str:
    parts = (
        f"Kinerja {r.name(k)}:\n- Pendapatan: Rp{number(r.value(k))} miliar\n- Jumlah gerai: 12"
        for k in r.stated
    )
    return "\n\n".join(parts)


def with_profit(r: Report) -> str:
    return " ".join(
        f"Pada {r.name(k)}, pendapatan perseroan Rp{number(r.value(k))} miliar dan laba bersihnya"
        f" Rp{number(r.value(k) // 7)} miliar."
        for k in r.stated
    )


def with_segment(r: Report) -> str:
    extra = (
        f"Segmen ritel menyumbang pendapatan Rp{number(r.value(k) // 3)} miliar pada {r.name(k)}."
        for k in r.stated
    )
    return sentences(r) + " " + " ".join(extra)


def with_target(r: Report) -> str:
    target = number(r.value(("FY", 2030)) + 777)
    return f"Perseroan menargetkan pendapatan Rp{target} miliar sepanjang 2030. {sentences(r)}"


def in_turn(r: Report) -> str:
    names = [r.name(k) for k in r.stated]
    amounts = [f"Rp{number(r.value(k))} miliar" for k in r.stated]
    if len(names) == 1:
        return f"Pendapatan {names[0]} {amounts[0]}."
    both = (", ".join(part[:-1]) + " dan " + part[-1] for part in (names, amounts))
    return "Pendapatan {} masing-masing {}.".format(*both)


def compared(r: Report) -> str:
    lines = []
    for code in dict.fromkeys(c for c, _ in r.stated):
        now = f"Pendapatan {r.name((code, 2030))} Rp{number(r.value((code, 2030)))} miliar"
        before = f"Rp{number(r.value((code, 2029)))} miliar pada periode yang sama tahun lalu"
        both = (code, 2029) in r.stated
        lines.append(f"{now}, dibandingkan {before}." if both else f"{now}.")
    return " ".join(lines)


def quarter_by_name(r: Report) -> str:
    """Totals since January under the name of a quarter, the way press releases do it."""
    loose = {"1H": "kuartal II", "9M": "kuartal III", "FY": "kuartal IV"}
    return " ".join(
        f"Hingga {loose[c]} {y}, pendapatan perseroan Rp{number(r.value((c, y)))} miliar."
        if c in loose
        else f"Pendapatan {r.name((c, y))} Rp{number(r.value((c, y)))} miliar."
        for c, y in r.stated
    )


STYLES: list[Callable[[Report], str]] = [
    sentences, amount_first, listed, in_millions, table, by_period, with_profit, with_segment,
    with_target, in_turn, compared, quarter_by_name,
]  # fmt: skip


def outcome(report: Report, style: Callable[[Report], str], rng: random.Random) -> str:
    code = rng.choice(sorted(QUARTERS.keys() - {"2H"}))
    growth = rng.random() < 0.3
    asked = NAMES[code][0].format(y=2030)
    question = f"Berapa pendapatan Samudra Uji pada {asked}?"
    if growth:
        question = f"Berapa persen pertumbuhan pendapatan Samudra Uji pada {asked} (YoY)?"
    keys: list[Key] = [(code, 2030), *([(code, 2029)] if growth else [])]
    text = style(report)
    passage = Passage(1, "d#1", "Ringkasan", "PT Samudra Uji Tbk", None, None, text)
    request = read_report_request(question)
    assert request is not None, question
    result = work_out(question, [passage], request)
    settled = all(report.settles(k) for k in keys)
    about = f"{question}\n{text}\n{result}"
    if isinstance(result, Calculation):
        assert settled, f"made up:\n{about}"
        now, *before = (report.value(k) * 10**8 for k in keys)
        right = (now - before[0]) / before[0] * 100 if before else now
        assert abs(float(result.result) - right) <= max(abs(right) * 1e-6, 1e-6), f"wrong:\n{about}"
        return "solved"
    if isinstance(result, Gap):
        assert not settled, f"called missing:\n{about}"
        return "gap"
    return "left open, solvable" if settled else "left open"


@pytest.mark.parametrize("style", STYLES, ids=lambda s: s.__name__)
def test_never_wrong(style: Callable[[Report], str]) -> None:
    rng = random.Random(style.__name__)
    seen = Counter(outcome(Report(rng), style, rng) for _ in range(100))
    solvable = seen["solved"] + seen["left open, solvable"]
    # Columns that all say "Q3" could hold nine months, so a few tables are left open on purpose.
    assert seen["solved"] >= (0.85 if style is table else 0.95) * solvable
