"""Plain-text formatter and sentence splitting (SPEC 11 step 7)."""

from __future__ import annotations

import datetime as dt
import re

import pytest

from indoground.checks.format import no_latex, no_markdown_artifacts
from indoground.io import read_items
from indoground.layer.formatter import latex_to_text, markdown_to_text, plain_text, source_list
from indoground.layer.passages import Passage
from indoground.layer.sentences import (
    cited_numbers,
    join_sentences,
    keep_citations,
    split_sentences,
)
from indoground.parse_id import find_math_values, find_numbers
from indoground.paths import SEED_FILE
from indoground.schema import Extraction, Generation

PLAIN_ITEM = next(i for i in read_items(SEED_FILE) if i.channel == "plain_text")

LATEX = [
    # The four conversions SPEC 11 names.
    ("$x^2$", "x²"),
    (r"\(\frac{a}{b}\)", "a/b"),
    (r"$\sqrt{x}$", "√x"),
    (r"$\pm 4$", "± 4"),
    # Delimiters.
    (r"\[ x = 2 \]", " x = 2 "),
    ("$$x = 2$$", "x = 2"),
    # Fractions keep their meaning on one line.
    (r"$\frac{a+b}{2}$", "(a+b)/2"),
    (r"$\frac{1}{2}x$", "(1/2)x"),
    (r"$2\frac{1}{2}$", "2 1/2"),
    (r"$\dfrac{22}{7} \times 7^2$", "22/7 × 7²"),
    (r"$\frac{\frac{1}{2}}{3}$", "(1/2)/3"),
    (
        r"$x = \frac{-b \pm \sqrt{b^2 - 4ac}}{2a}$",
        "x = (-b ± √(b² - 4ac))/2a",
    ),
    (r"$\sqrt[3]{27} = 3$", "∛27 = 3"),
    # Powers and indexes.
    ("$x^{10} + x^{n+1}$", "x¹⁰ + xⁿ⁺¹"),
    ("$2^{-3}$", "2⁻³"),
    ("$a^{bc}$", "a^bc"),
    ("$x_1 = 2, x_{2} = 3$", "x₁ = 2, x₂ = 3"),
    (r"$90^\circ$", "90°"),
    # Units, money and separators.
    (r"$49\text{ cm}^2$", "49 cm²"),
    (r"$154 \, \text{cm}^2$", "154 cm²"),
    (r"Rp$2{,}5$ juta", "Rp2,5 juta"),
    (r"$15\%$", "15%"),
    (r"\$5", "$5"),
    # Wrappers and layout.
    (r"$\boxed{x = 2}$", "x = 2"),
    (r"$\mathbf{x} \cdot \left( y + 1 \right)$", "x · ( y + 1 )"),
    (r"$\{2, 3\}$", "{2, 3}"),
    (r"$a \leq b \neq c \approx \pi$", "a ≤ b ≠ c ≈ π"),
    (r"\begin{aligned} x &= 2 \\ y &= 3 \end{aligned}", " x = 2 \n y = 3 "),
    # Broken or unknown LaTeX still leaves no markup.
    (r"$\frac{1}{2$", "1/2"),
    (r"\unknowncmd{5}", "unknowncmd5"),
    (r"Hasil \(x = 2", "Hasil x = 2"),
    (r"$$\begin{cases} x = 1 \\ y = 2 \end{cases}$$", " x = 1 \n y = 2 "),
    (r"Isi file_a & b \times 2", "Isi file_a & b × 2"),
]


@pytest.mark.parametrize(("latex", "text"), LATEX)
def test_latex_to_text(latex: str, text: str) -> None:
    # Runs of spaces are cut later, for the whole answer.
    assert re.sub(" +", " ", latex_to_text(latex)) == text


@pytest.mark.parametrize(
    "text",
    [
        "Harganya US$5 dan US$6.",
        "Harganya $5 dan $6 per kg.",
        "Pendapatan Rp3,25 triliun [1][2].",
        "Buka https://contoh.example/a_b/x^y?z=1_2 ya",
        "file_name dan nama_1x",
        "x² − 5x + 6 = 0, jadi x₁ = 2",
        "Kurawal {biasa} & tanda ~ tetap.",
    ],
)
def test_text_without_latex_is_left_alone(text: str) -> None:
    assert latex_to_text(text) == text


def test_plain_powers_become_unicode() -> None:
    assert latex_to_text("x^2 - 5x + 6 = 0, x_1 = 2, (a+b)^2, 10^-3") == (
        "x² - 5x + 6 = 0, x₁ = 2, (a+b)², 10⁻³"
    )


def test_values_survive_the_conversion() -> None:
    answer = r"Jadi $x_1 = \frac{1}{2}$ atau $x_2 = -3$. Harga: $\text{Rp}2.040.000$."
    text = plain_text(answer)
    assert text == "Jadi x₁ = 1/2 atau x₂ = -3. Harga: Rp2.040.000."
    assert find_math_values(text) == [0.5, -3.0]
    assert [(n.value, n.unit) for n in find_numbers(text)][-1] == (2_040_000.0, "IDR")


MARKDOWN = [
    ("## Jawaban\n**Tebal** dan *miring* dan `kode`", "Jawaban\nTebal dan miring dan kode"),
    ("* satu\n* dua\n  + tiga", "- satu\n- dua\n  - tiga"),
    ("2*3*4 dan 5 * 6 * 7", "2*3*4 dan 5 * 6 * 7"),
    ("atas\n---\nbawah", "atas\nbawah"),
    ("```python\nx = 1\n```", "x = 1\n"),
    ("[BPS](https://www.bps.go.id/id)", "BPS (https://www.bps.go.id/id)"),
    ("[https://a.id](https://a.id)", "https://a.id"),
    ("Naik 5% [1](https://a.id/x)", "Naik 5% 1 (https://a.id/x)"),
    (
        "| Bahan | Rp |\n|---|---|\n| Beras | Rp14.000 |\n| Gula | |",
        "- Beras: Rp14.000\n- Gula",
    ),
    (
        "| Tahun | Laba | Rugi |\n|:--|--:|--:|\n| 2030 | 4 | 1 |\nSelesai",
        "- 2030: Laba 4; Rugi 1\nSelesai",
    ),
    ("a | b bukan tabel", "a | b bukan tabel"),
]


@pytest.mark.parametrize(("markdown", "text"), MARKDOWN)
def test_markdown_to_text(markdown: str, text: str) -> None:
    assert markdown_to_text(markdown) == text


@pytest.mark.parametrize("answer", [a for a, _ in LATEX] + [a for a, _ in MARKDOWN])
def test_the_result_passes_the_benchmark_checks(answer: str) -> None:
    generation = Generation(
        run_id="r",
        system_id="s",
        mode="layer",
        item_id=PLAIN_ITEM.id,
        prompt_hash="h",
        messages=[],
        output_text=plain_text("Hasil:\n" + answer),
        created_at=dt.datetime(2026, 12, 29, tzinfo=dt.UTC),
    )
    # A lone "$5" is money, so the check accepts it as well.
    for check in (no_latex, no_markdown_artifacts):
        result = check(PLAIN_ITEM, generation, Extraction())
        assert result.status == "pass", generation.output_text
        assert not result.detail.get("warnings")


def test_formatting_twice_changes_nothing() -> None:
    for answer, _ in LATEX + MARKDOWN:
        once = plain_text(answer)
        assert plain_text(once) == once


def test_source_list() -> None:
    def source(number: int, url: str | None, published: dt.date | None) -> Passage:
        return Passage(number, "c", "Laba naik 12%", "Badan Contoh", url, published, "teks")

    assert source_list([]) == ""
    text = source_list(
        [
            source(2, "https://contoh.example/a", dt.date(2030, 2, 5)),
            source(4, None, None),
        ]
    )
    assert text == (
        "Sumber:\n[2] Badan Contoh, 5 Februari 2030: https://contoh.example/a\n[4] Badan Contoh"
    )


# --- Sentences ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "sentences"),
    [
        ("Naik 5%. Turun lagi.", ["Naik 5%.", "Turun lagi."]),
        (
            "Harga Rp2.040.000 pukul 17.30 WIT. Lalu?",
            ["Harga Rp2.040.000 pukul 17.30 WIT.", "Lalu?"],
        ),
        ("PT Maju Jaya Tbk. Mencatat laba.", ["PT Maju Jaya Tbk. Mencatat laba."]),
        ("UU No. 27 Tahun 2022 berlaku.", ["UU No. 27 Tahun 2022 berlaku."]),
        ("Naik 5%. [1] Turun 3%.[2][3] Selesai", ["Naik 5%. [1]", "Turun 3%.[2][3]", "Selesai"]),
        ("1. Satu\n2. Dua", ["1. Satu", "2. Dua"]),
        ("  Awal.\n\nBaru  ", ["  Awal.", "Baru"]),
        ("Lihat bps.go.id. Datanya ada.", ["Lihat bps.go.id.", "Datanya ada."]),
        ("", []),
    ],
)
def test_split_sentences(text: str, sentences: list[str]) -> None:
    split = split_sentences(text)
    assert [s.text for s in split] == sentences
    if sentences:
        assert join_sentences(split) == text


def test_citations() -> None:
    assert cited_numbers("a [2], b [1, 2] c [3][10] [x]") == [2, 1, 3, 10]
    assert keep_citations("Naik 5% [1, 9]. Turun [9].", {1}) == "Naik 5% [1]. Turun."
