"""Citation verifier: does each sentence follow from the source it cites? (SPEC 11 step 6)

Two tests, the exact one first:

1. Figures. Every amount, percentage and count in a sentence must be in the cited passages, in the
   question, or in a tool result. A sum, difference or change also counts when the answer shows the
   two source figures behind it and the arithmetic is right.
2. Contradiction. An Indonesian NLI model compares the sentence with the closest part of the cited
   passages. It is right about 74% of the time on easy pairs and 61% on hard ones, so it only
   rejects a sentence it is confident is contradicted. A verdict of "neutral" rejects nothing.

The model needs the optional packages in the `layer` group. `NumbersOnly` stands in without them.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from itertools import permutations
from pathlib import Path
from typing import Any, Literal, Protocol

import yaml
from pydantic import BaseModel, ConfigDict, Field

from indoground.io import sha256_file
from indoground.layer.evidence import Evidence, figures
from indoground.layer.formatter import latex_to_text
from indoground.layer.passages import Passage
from indoground.layer.sentences import (
    CITATION,
    Sentence,
    cited_numbers,
    join_sentences,
    keep_citations,
    split_sentences,
)
from indoground.parse_id import (
    ParsedNumber,
    find_numbers,
    find_urls,
)

WEIGHTS = "model.safetensors"
NUMBER_SLACK = 0.005
GROWTH_SLACK = 0.15  # percentage points, as in the period guard
_WORD = re.compile(r"[a-z0-9]+")
_SCALED = re.compile(r"(?i)[a-z%]")  # "miliar", "persen", "%": the unit is written with it
_NUMERAL = re.compile(r"\d[\d.,]*\d|\d")
# Saying that something was not found, or where to look, is not a claim about the world.
_DECLINES = re.compile(
    r"(?i)\b(?:tidak|belum|nggak|tak)\s+(?:\w+\s+){0,3}?(?:ditemukan|menemukan|tersedia|ada|memuat"
    r"|menyebutkan|mencantumkan|tercantum|bisa|dapat)\b|\b(?:silakan|silahkan|cek|kunjungi)\b"
)


class NliError(RuntimeError):
    pass


class NliSettings(BaseModel):
    """`configs/verifier.yaml`."""

    model_config = ConfigDict(extra="forbid")

    model: str
    revision: str = Field(pattern=r"^[0-9a-f]{40}$")
    model_file_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    max_tokens: int = Field(default=512, gt=0)
    # How sure the model must be that a sentence is contradicted before it is rejected.
    contradiction: float = Field(default=0.9, gt=0.5, le=1.0)
    window_sentences: int = Field(default=3, gt=0)
    windows: int = Field(default=3, gt=0)


def load_nli_settings(path: Path) -> NliSettings:
    return NliSettings.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")) or {})


@dataclass(frozen=True)
class NliScore:
    entailment: float
    neutral: float
    contradiction: float


class NliModel(Protocol):
    name: str

    def scores(self, premises: Sequence[str], hypothesis: str) -> list[NliScore]: ...

    def versions(self) -> dict[str, str]: ...


class NumbersOnly:
    """No NLI model: only the figure test applies."""

    name = "numbers-only"

    def scores(self, premises: Sequence[str], hypothesis: str) -> list[NliScore]:
        return [NliScore(0.0, 1.0, 0.0) for _ in premises]

    def versions(self) -> dict[str, str]:
        return {}


class TransformersNli:
    """The pinned Hugging Face model, on a GPU when there is one."""

    def __init__(self, settings: NliSettings) -> None:
        try:
            import huggingface_hub
            import torch
            import transformers
        except ImportError as exc:
            raise NliError(
                "the verifier's model needs `transformers` and `torch`: uv sync --extra layer"
            ) from exc
        self.settings = settings
        self.name = f"{settings.model}@{settings.revision[:12]}"
        self._torch = torch
        self._versions = {"torch": torch.__version__, "transformers": transformers.__version__}
        weights = Path(
            huggingface_hub.hf_hub_download(settings.model, WEIGHTS, revision=settings.revision)
        )
        if sha256_file(weights) != settings.model_file_sha256:
            raise NliError(f"{settings.model}: {WEIGHTS} is not the pinned file")
        source = {"pretrained_model_name_or_path": settings.model, "revision": settings.revision}
        self._tokenizer = transformers.AutoTokenizer.from_pretrained(**source)
        self._model = transformers.AutoModelForSequenceClassification.from_pretrained(
            **source, use_safetensors=True
        )
        self._model.eval()
        self._device = "cuda" if torch.cuda.is_available() else "cpu"
        self._model.to(self._device)
        self._order = label_order(self._model.config.id2label)

    def versions(self) -> dict[str, str]:
        return dict(self._versions)

    def scores(self, premises: Sequence[str], hypothesis: str) -> list[NliScore]:
        if not premises:
            return []
        batch = self._tokenizer(
            list(premises),
            [hypothesis] * len(premises),
            truncation=True,
            max_length=self.settings.max_tokens,
            padding=True,
            return_tensors="pt",
        ).to(self._device)
        with self._torch.no_grad():
            rows = self._model(**batch).logits.softmax(dim=-1).tolist()
        return [NliScore(*(row[i] for i in self._order)) for row in rows]


def label_order(id2label: dict[Any, str]) -> tuple[int, int, int]:
    """Positions of entailment, neutral and contradiction. The order differs between models."""
    by_name = {str(label).lower(): int(index) for index, label in id2label.items()}
    try:
        return by_name["entailment"], by_name["neutral"], by_name["contradiction"]
    except KeyError as exc:
        raise NliError(f"unexpected NLI labels: {id2label}") from exc


# --- One sentence ---------------------------------------------------------------------------

Reason = Literal["number", "contradiction"]


@dataclass(frozen=True)
class Decision:
    sentence: str
    citations: tuple[int, ...]
    supported: bool
    reason: Reason | None = None
    detail: str | None = None
    entailment: float | None = None
    contradiction: float | None = None
    marks: tuple[int, ...] | None = None  # the right source numbers, when the answer's are wrong

    def trace(self) -> dict[str, Any]:
        row = {"sentence": self.sentence, "citations": list(self.citations)}
        if self.marks is not None:
            row["marks"] = list(self.marks)
        row |= {"supported": self.supported, "reason": self.reason, "detail": self.detail}
        for name in ("entailment", "contradiction"):
            value = getattr(self, name)
            row[name] = None if value is None else round(value, 4)
        return row


def _numeral(text: str) -> str:
    match = _NUMERAL.search(text)
    return re.sub(r"[.,]", "", match[0]) if match else ""


@dataclass
class _Known:
    """Figures a sentence may repeat."""

    values: list[ParsedNumber] = field(default_factory=list)
    numerals: set[str] = field(default_factory=set)

    @classmethod
    def of(cls, texts: Iterable[str]) -> _Known:
        known = cls()
        for text in texts:
            found = find_numbers(text)
            known.values += found
            bare = (n.text.removeprefix("Rp") for n in found)
            known.numerals |= {_numeral(text) for text in bare if not _SCALED.search(text)}
        return known

    def has(self, number: ParsedNumber) -> bool:
        for other in self.values:
            if None not in (other.unit, number.unit) and other.unit != number.unit:
                continue
            a, b = abs(other.value), abs(number.value)  # "turun 3%" against "-3%"
            if abs(a - b) <= NUMBER_SLACK * max(a, b):
                return True
        # A table writes 243.869 under "dalam miliar rupiah"; the answer says Rp243.869 miliar.
        numeral = _numeral(number.text)
        return len(numeral) >= 3 and numeral in self.numerals


def _worked_out(number: ParsedNumber, shown: Sequence[ParsedNumber]) -> bool:
    """Whether a figure is the sum, difference or percent change of two others in the answer."""
    target = abs(number.value)
    for a, b in permutations({(n.value, n.unit) for n in shown}, 2):
        if a[1] != b[1]:
            continue
        if number.unit == a[1]:
            results = (a[0] - b[0], a[0] + b[0])
            if any(r and abs(abs(r) - target) <= NUMBER_SLACK * abs(r) for r in results):
                return True
        elif number.unit == "percent" and b[0]:
            if abs(abs((a[0] - b[0]) / b[0] * 100) - target) <= GROWTH_SLACK:
                return True
    return False


def windows(text: str, size: int) -> list[str]:
    """Overlapping groups of sentences, so a long passage fits the NLI model."""
    sentences = [s.text.strip() for s in split_sentences(text)]
    if len(sentences) <= size:
        return [" ".join(sentences)] if sentences else []
    step = max(1, size - 1)
    return [" ".join(sentences[i : i + size]) for i in range(0, len(sentences) - 1, step)]


def _overlap(window: str, words: set[str]) -> float:
    there = set(_WORD.findall(window.lower()))
    return len(there & words) / (len(there) ** 0.5 or 1.0)


@dataclass
class Verifier:
    nli: NliModel
    settings: NliSettings
    evidence: bool = False  # layer 0.2: look figures up with `evidence.py`, and correct the marks
    chains: bool = False  # layer 0.3: a figure that was worked out can be used in the next sum

    def _contradicted(self, claim: str, sources: list[Passage]) -> tuple[bool, NliScore | None]:
        words = set(_WORD.findall(claim.lower()))
        options = [w for p in sources for w in windows(p.text, self.settings.window_sentences)]
        options.sort(key=lambda w: -_overlap(w, words))
        scores = self.nli.scores(options[: self.settings.windows], claim)
        if not scores:
            return False, None
        # The closest part decides, unless another part of the source supports the sentence.
        entailed = any(s.entailment > max(s.neutral, s.contradiction) for s in scores)
        closest = scores[0]
        return not entailed and closest.contradiction >= self.settings.contradiction, closest

    def check(
        self, answer: str, passages: Sequence[Passage], question: str, tools: Sequence[str] = ()
    ) -> list[Decision]:
        """One decision per sentence of the answer."""
        by_number = {p.number: p for p in passages}
        allowed = _Known.of([question, *tools])
        decisions = []
        sentences = split_sentences(answer)
        everywhere = _Known.of(p.text for p in passages)
        shown = [n for s in sentences for n in figures(s.text) if everywhere.has(n)]
        evidence = Evidence(passages) if self.evidence else None
        for sentence in sentences:
            citations = tuple(n for n in cited_numbers(sentence.text) if n in by_number)
            claim = latex_to_text(keep_citations(sentence.text, set())).replace("**", "").strip()
            marks = citations
            if evidence:
                backing = evidence.back(sentence.text, citations)
                outside, marks = backing.unstated, backing.marks
            # A sentence without a mark may lean on any of the passages.
            sources = [by_number[n] for n in marks] or list(passages)
            if evidence is None:
                in_sources = _Known.of(p.text for p in sources)
                outside = [n for n in figures(sentence.text) if not in_sources.has(n)]
            better = marks if marks != citations else None
            unknown = []
            for number in outside:
                if allowed.has(number):
                    continue
                if not _worked_out(number, shown):
                    unknown.append(number)
                elif self.chains:
                    shown.append(number)
            if unknown:
                names = ", ".join(dict.fromkeys(n.text.strip() for n in unknown))
                decisions.append(Decision(claim, citations, False, "number", names))
                continue
            # A figure that no passage states leaves the model nothing to compare it with.
            if not marks or outside or _DECLINES.search(claim):
                decisions.append(Decision(claim, citations, True, marks=better))
                continue
            against, score = self._contradicted(claim, sources)
            decisions.append(
                Decision(
                    claim,
                    citations,
                    not against,
                    "contradiction" if against else None,
                    entailment=score.entailment if score else None,
                    contradiction=score.contradiction if score else None,
                    marks=better,
                )
            )
        return decisions


# --- The whole answer -----------------------------------------------------------------------


def drop_unsupported(answer: str, decisions: Sequence[Decision]) -> str:
    """The answer without the rejected sentences, and with the corrected source numbers."""
    sentences = split_sentences(answer)
    kept = [
        Sentence(s.text if d.marks is None else with_marks(s.text, d.marks), s.after)
        for s, d in zip(sentences, decisions, strict=True)
        if d.supported
    ]
    return join_sentences(kept).strip()


def with_marks(sentence: str, numbers: Sequence[int]) -> str:
    """The sentence with these source numbers in place of its own."""
    marks = "".join(f"[{n}]" for n in numbers)
    first = CITATION.search(sentence)
    if first:
        rest = keep_citations(sentence[first.end() :], set())
        return f"{sentence[: first.start()]}{marks}{rest}"
    body = sentence.rstrip(".!? ")
    return f"{body} {marks}{sentence[len(body) :].strip() or '.'}"


def says_nothing(answer: str) -> bool:
    """True when only list marks, headings or a lead-in are left."""
    left = [s.text.strip() for s in split_sentences(answer)]
    return not any(len(_WORD.findall(s.lower())) >= 3 and not s.endswith(":") for s in left)


# "Sumber:" or a list mark with nothing after it any more.
_EMPTY_LABEL = re.compile(
    r"(?m)^[ \t]*(?:(?:[-*•]|\d+\.)[ \t]*(?:(?:Sumber|Tautan|Link|URL)[ \t]*:?)?"
    r"|(?:Sumber|Tautan|Link|URL)[ \t]*:?)[ \t]*$\n?"
)
_MARKDOWN_LINK = re.compile(r"\[([^\[\]\n]+)\]\((https?://[^\s()]+(?:\([^\s()]*\)[^\s()]*)*)\)")


def strip_unknown_urls(answer: str, known: Iterable[str]) -> tuple[str, list[str]]:
    """Remove links the search did not return; a Markdown link keeps its words."""
    allowed = set(known)
    removed: list[str] = []

    def keep_words(match: re.Match[str]) -> str:
        if match[2] in allowed:
            return match[0]
        removed.append(match[2])
        return "" if find_urls(match[1]) else match[1]

    text = _MARKDOWN_LINK.sub(keep_words, answer)
    for url in reversed(find_urls(text)):
        if url.url not in allowed:
            removed.append(url.url)
            text = text[: url.start] + text[url.end :]
    if not removed:
        return answer, []
    text = re.sub(r"<\s*>|\(\s*\)|\[\s*\]", "", text)
    text = re.sub(r"(?m)[ \t]+([.,;:!?])(?=\s|$)", r"\1", text)
    text = re.sub(r"(?m)(?<=\S)[ \t]+$", "", _EMPTY_LABEL.sub("", text))
    return re.sub(r"(?<=\S)[ \t]{2,}", " ", text).strip(), list(dict.fromkeys(removed))


__all__ = [
    "Decision",
    "NliError",
    "NliModel",
    "NliScore",
    "NliSettings",
    "NumbersOnly",
    "TransformersNli",
    "Verifier",
    "drop_unsupported",
    "keep_citations",
    "load_nli_settings",
    "says_nothing",
    "strip_unknown_urls",
]
