"""Citation verifier with a stub NLI model (SPEC 11 step 6)."""

from __future__ import annotations

import datetime as dt
import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest
from layer_helpers import NLI_SETTINGS, StubNli

from indoground.io import sha256_file
from indoground.layer.passages import Passage
from indoground.layer.verifier import (
    Decision,
    NliError,
    NliScore,
    NumbersOnly,
    TransformersNli,
    Verifier,
    drop_unsupported,
    label_order,
    load_nli_settings,
    says_nothing,
    strip_unknown_urls,
    windows,
)
from indoground.paths import VERIFIER_FILE

ONE = "Laba bersih kuartal I 2030 sebesar Rp1.250 miliar, naik 12,5% dibanding tahun lalu."
TWO = "Jumlah gerai 48 unit. Rugi selisih kurs turun menjadi -3,2%. Dalam miliar rupiah: 243.869."


def source(number: int, text: str) -> Passage:
    return Passage(
        number, f"s{number}", "Judul", "Badan Contoh", None, dt.date(2030, 5, 1), text, None
    )


SOURCES = [source(1, ONE), source(2, TWO)]


def check(answer: str, nli: StubNli | None = None, **more) -> list[Decision]:  # noqa: ANN003
    verifier = Verifier(nli or StubNli(), NLI_SETTINGS)
    return verifier.check(answer, SOURCES, more.get("question", "Berapa?"), more.get("tools", ()))


@pytest.mark.parametrize(
    "answer",
    [
        "Laba bersih Rp1.250 miliar [1].",
        "Laba bersih Rp1,25 triliun [1].",  # another way to write it
        "Laba bersih sekitar Rp1,253 triliun [1].",  # within half a percent
        "Naik 12,5 persen [1].",
        "Selisih kurs turun 3,2% [2].",  # the source writes a minus sign
        "Nilainya Rp243.869 miliar [2].",  # the unit stands above the table
        "Ada 48 gerai [2].",
        r"Naik $12{,}5\%$ [1].",
        "Ada 48 gerai dan laba Rp1.250 miliar [1][2].",
        "Laba bersih Rp1.250 miliar.",  # no mark: any source may hold it
        # Dates, times, years and periods are not figures.
        "Pada 3 Mei 2031 pukul 17.30 WIB, untuk kuartal II 2031, laba naik [1].",
    ],
)
def test_supported_figures(answer: str) -> None:
    assert [d.supported for d in check(answer)] == [True]


@pytest.mark.parametrize(
    ("answer", "detail"),
    [
        ("Laba bersih Rp1.350 miliar [1].", "Rp1.350 miliar"),
        ("Laba bersih Rp1.250 triliun [1].", "Rp1.250 triliun"),  # a thousand times too much
        ("Naik 21,5% [1].", "21,5%"),
        ("Ada 48 gerai [1].", "48"),  # true, but in the other source
        ("Ada 84 gerai.", "84"),
    ],
)
def test_figures_that_are_in_no_cited_source(answer: str, detail: str) -> None:
    (decision,) = check(answer)
    assert (decision.supported, decision.reason, decision.detail) == (False, "number", detail)


def test_a_figure_scaled_by_its_table_needs_three_digits() -> None:
    # "48" with another unit is no table value written out; "243.869" is.
    assert not check("Labanya Rp48 miliar [2].")[0].supported


def test_figures_from_the_question_and_the_tools_are_allowed() -> None:
    nli = StubNli(contradicted=["Rp999"])
    tools = ["Laba kuartal III 2030 = Rp999 miliar"]
    (decision,) = check("Selisihnya Rp999 miliar dari 17 cabang [1].", nli, tools=tools,
                        question="Berapa laba 17 cabang?")  # fmt: skip
    assert decision.supported
    assert nli.asked == []  # the source does not hold a computed figure, so there is no test


WORKING = "Laba Rp1.250 miliar [1] dan kas Rp250 miliar [3]."


@pytest.mark.parametrize(
    ("answer", "ok"),
    [
        (f"{WORKING} Selisihnya Rp1.000 miliar.", True),
        (f"{WORKING} Selisihnya Rp1 triliun [1][3].", True),
        (f"{WORKING} Jumlahnya Rp1,5 triliun [1][3].", True),
        (f"{WORKING} Laba lebih besar 400% [1][3].", True),
        (f"{WORKING} Selisihnya Rp1.100 miliar.", False),  # wrong arithmetic
        (f"{WORKING} Laba lebih besar 380% [1][3].", False),
        ("Selisihnya Rp1.000 miliar [1][3].", False),  # the working is not shown
        # An invented figure cannot support another one.
        ("Laba Rp1.250 miliar [1] dan utang Rp150 miliar [3]. Selisihnya Rp1.100 miliar.", False),
    ],
)
def test_a_worked_out_figure_needs_its_working(answer: str, ok: bool) -> None:
    sources = [*SOURCES, source(3, "Kas pada akhir kuartal sebesar Rp250 miliar.")]
    decisions = Verifier(StubNli(), NLI_SETTINGS).check(answer, sources, "Berapa selisihnya?")
    assert decisions[-1].supported == ok


def test_contradiction_needs_confidence() -> None:
    nli = StubNli(contradicted=["merugi"])
    decisions = check("Perusahaan merugi [1]. Perusahaan untung [1].", nli)
    assert [(d.supported, d.reason) for d in decisions] == [(False, "contradiction"), (True, None)]
    assert decisions[0].contradiction == 0.95
    strict = NLI_SETTINGS.model_copy(update={"contradiction": 0.99})
    (kept,) = Verifier(nli, strict).check("Perusahaan merugi [1].", SOURCES, "Berapa?")
    assert kept.supported


def test_another_part_of_the_source_can_support_the_sentence() -> None:
    parts = ["Laba naik tajam.", "Hal lain.", "Cuaca cerah.", "Kapal tiba.", "Laba turun tipis."]
    nli = StubNli(contradicted=["Laba naik"], entailed_by=["Laba naik tajam"])
    verifier = Verifier(nli, NLI_SETTINGS)
    (decision,) = verifier.check("Laba naik [1].", [source(1, " ".join(parts))], "Berapa?")
    assert decision.supported
    premises, claim = nli.asked[0]
    assert claim == "Laba naik." and len(premises) == 2


def test_sentences_without_a_source_or_that_decline_skip_the_model() -> None:
    nli = StubNli(contradicted=["laba", "ditemukan"])
    decisions = check("Datanya tidak ditemukan di sumber [1]. Berikut laba perusahaan.", nli)
    assert all(d.supported for d in decisions) and nli.asked == []


def test_unknown_marks_are_not_citations() -> None:
    assert check("Laba naik [7].")[0].citations == ()


def test_windows_overlap_and_cover_everything() -> None:
    text = " ".join(f"Kalimat ke-{n} selesai." for n in range(1, 8))
    cut = windows(text, 3)
    assert cut[0] == "Kalimat ke-1 selesai. Kalimat ke-2 selesai. Kalimat ke-3 selesai."
    assert all(any(f"ke-{n} " in part for part in cut) for n in range(1, 8))
    assert windows("Satu saja.", 3) == ["Satu saja."] and windows("", 3) == []


def test_drop_unsupported_keeps_the_layout() -> None:
    answer = (
        "Laba bersih Rp1.250 miliar [1]. Ada 84 gerai [2].\n\n- Naik 12,5% [1].\n- Naik 99% [1]."
    )
    text = drop_unsupported(answer, check(answer))
    assert text == "Laba bersih Rp1.250 miliar [1]. - Naik 12,5% [1]." or text == (
        "Laba bersih Rp1.250 miliar [1]. \n\n- Naik 12,5% [1]."
    )


@pytest.mark.parametrize(
    ("text", "empty"),
    [("", True), ("Berikut datanya:", True), ("- ", True), ("Laba bersih naik [1].", False)],
)
def test_says_nothing(text: str, empty: bool) -> None:
    assert says_nothing(text) == empty


KNOWN = "https://contoh.example/a"


@pytest.mark.parametrize(
    ("answer", "text", "removed"),
    [
        (f"Lihat {KNOWN}.", f"Lihat {KNOWN}.", []),
        ("Lihat https://palsu.example/x.", "Lihat.", ["https://palsu.example/x"]),
        (
            "Naik [BPS](https://palsu.example/x) lagi.\n\nBaris dua.",
            "Naik BPS lagi.\n\nBaris dua.",
            ["https://palsu.example/x"],
        ),
        (f"Naik [BPS]({KNOWN}).", f"Naik [BPS]({KNOWN}).", []),
        (
            "Naik 5%.\n\nSumber: https://palsu.example/x\nSelesai",
            "Naik 5%.\n\nSelesai",
            ["https://palsu.example/x"],
        ),
        (
            "Naik (https://palsu.example/x).\n- https://palsu.example/y",
            "Naik.",
            ["https://palsu.example/y", "https://palsu.example/x"],
        ),
    ],
)
def test_strip_unknown_urls(answer: str, text: str, removed: list[str]) -> None:
    assert strip_unknown_urls(answer, [KNOWN]) == (text, removed)


def test_label_order() -> None:
    assert label_order({0: "neutral", 1: "contradiction", 2: "entailment"}) == (2, 0, 1)
    assert label_order({"0": "ENTAILMENT", "1": "NEUTRAL", "2": "CONTRADICTION"}) == (0, 1, 2)
    with pytest.raises(NliError):
        label_order({0: "LABEL_0"})


def test_the_pinned_settings_load() -> None:
    settings = load_nli_settings(VERIFIER_FILE)
    assert settings.model == "w11wo/indonesian-roberta-base-indonli"


def test_missing_packages_are_named(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "torch", None)
    with pytest.raises(NliError, match="--extra layer"):
        TransformersNli(NLI_SETTINGS)


class _Rows(list):
    """Stands in for a tensor of logits."""

    def softmax(self, dim: int) -> _Rows:
        assert dim == -1
        return self

    def tolist(self) -> list:
        return list(self)


def _fake_libraries(monkeypatch: pytest.MonkeyPatch, weights: Path) -> list[dict]:
    """Small stand-ins for torch, transformers and huggingface_hub, and what they were asked."""
    calls: list[dict] = []

    class Batch(dict):
        def to(self, device: str) -> Batch:
            calls.append({"device": device})
            return self

    class Tokenizer:
        def __call__(self, premises: list, hypotheses: list, **options: object) -> Batch:
            calls.append({"premises": premises, "hypotheses": hypotheses, **options})
            return Batch(input_ids=premises)

    class Model:
        config = SimpleNamespace(id2label={0: "neutral", 1: "contradiction", 2: "entailment"})

        def eval(self) -> None: ...

        def to(self, device: str) -> None: ...

        def __call__(self, input_ids: list) -> SimpleNamespace:
            return SimpleNamespace(logits=_Rows([0.2, 0.7, 0.1] for _ in input_ids))

    def load(made: object):  # noqa: ANN202
        def from_pretrained(**options: object) -> object:
            calls.append(options)
            return made

        return SimpleNamespace(from_pretrained=from_pretrained)

    def download(repo: str, name: str, revision: str) -> str:
        calls.append({"repo": repo, "name": name, "revision": revision})
        return str(weights)

    torch = SimpleNamespace(
        __version__="2.0", cuda=SimpleNamespace(is_available=lambda: False), no_grad=nullcontext
    )
    transformers = SimpleNamespace(
        __version__="5.0",
        AutoTokenizer=load(Tokenizer()),
        AutoModelForSequenceClassification=load(Model()),
    )
    hub = SimpleNamespace(hf_hub_download=download)
    for name, module in (
        ("torch", torch),
        ("transformers", transformers),
        ("huggingface_hub", hub),
    ):
        monkeypatch.setitem(sys.modules, name, module)
    return calls


def test_the_real_model_is_loaded_as_pinned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    weights = tmp_path / "model.safetensors"
    weights.write_bytes(b"weights")
    calls = _fake_libraries(monkeypatch, weights)
    pinned = NLI_SETTINGS.model_copy(update={"model_file_sha256": sha256_file(weights)})
    nli = TransformersNli(pinned)
    assert [c["revision"] for c in calls] == [pinned.revision] * 3
    assert calls[-1]["use_safetensors"] is True
    assert nli.scores([], "Laba naik.") == []
    assert nli.scores(["Satu.", "Dua."], "Laba naik.") == [NliScore(0.1, 0.2, 0.7)] * 2
    asked = calls[-2]
    assert asked["premises"] == ["Satu.", "Dua."] and asked["hypotheses"] == ["Laba naik."] * 2
    assert (asked["max_length"], asked["truncation"]) == (512, True)
    assert nli.versions() == {"torch": "2.0", "transformers": "5.0"}
    with pytest.raises(NliError, match="not the pinned file"):
        TransformersNli(NLI_SETTINGS)


def test_numbers_only_never_rejects_words() -> None:
    verifier = Verifier(NumbersOnly(), NLI_SETTINGS)
    decisions = verifier.check("Perusahaan merugi [1]. Ada 84 gerai [2].", SOURCES, "Berapa?")
    assert [d.supported for d in decisions] == [True, False]
