"""Sentences of an answer or a source, and the `[n]` marks in them."""

from __future__ import annotations

import re
from dataclasses import dataclass

# "Tbk.", "No.", "Rp." and initials do not end a sentence.
_ABBREVIATION = re.compile(
    r"(?i)(?:^|[\s(])(?:pt|cv|tbk|no|nomor|rp|dr|drs|ir|prof|jl|jln|st|dll|dsb|dst|dkk|a\.n|u\.p"
    r"|s\.d|h|hj|kab|kec|kel|vol|hal|pkl|pk|jan|feb|mar|apr|jun|jul|agu|sep|sept|okt|nov|des"
    r"|[a-z])\.$"
)
CITATION = re.compile(r"\[(\d{1,2}(?:\s*[,;]\s*\d{1,2})*)\]")
_END = re.compile(r"[.!?]+[\"”’)*_]*(?:\s*\[\d{1,2}(?:\s*[,;]\s*\d{1,2})*\][.]?)*(?=\s+(\S)|\s*$)")
_LIST_NUMBER = re.compile(r"^\s*\d{1,2}\.$")


@dataclass(frozen=True)
class Sentence:
    text: str
    after: str  # the white space that followed it, so an answer can be put back together


def split_sentences(text: str) -> list[Sentence]:
    """Sentences in order. Joining `text + after` of all of them gives the input back. A mark
    after the full stop ("... naik 5%. [1]") belongs to the sentence before it."""
    cuts: list[int] = []
    offset = 0
    for line in text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        start = 0
        for match in _END.finditer(body):
            following = match[1]
            said = body[start : match.end()]
            if following and (following.islower() or _LIST_NUMBER.match(said)):
                continue
            if following and _ABBREVIATION.search(body[: match.start() + 1]):
                continue
            cuts.append(offset + match.end())
            start = match.end()
        offset += len(line)
        cuts.append(offset - (len(line) - len(body)))
    sentences: list[Sentence] = []
    lead, at = "", 0
    for cut in [*dict.fromkeys(cuts), len(text)]:
        piece = text[at:cut]
        at = cut
        stripped = piece.lstrip()
        gap = piece[: len(piece) - len(stripped)]
        if sentences:
            last = sentences[-1]
            sentences[-1] = Sentence(last.text, last.after + gap)
        else:
            lead += gap
        if stripped:
            said = stripped.rstrip()
            sentences.append(Sentence(lead + said, stripped[len(said) :]))
            lead = ""
    return sentences


def join_sentences(sentences: list[Sentence]) -> str:
    return "".join(sentence.text + sentence.after for sentence in sentences)


def cited_numbers(text: str) -> list[int]:
    """`[1]`, `[1, 3]` and `[1][2]`, in order, without repeats."""
    numbers = [int(n) for match in CITATION.finditer(text) for n in re.findall(r"\d+", match[1])]
    return list(dict.fromkeys(numbers))


def keep_citations(text: str, known: set[int]) -> str:
    """Drop marks that point to no source."""

    def fix(match: re.Match[str]) -> str:
        numbers = [n for n in re.findall(r"\d+", match[1]) if int(n) in known]
        return f"[{', '.join(numbers)}]" if numbers else ""

    return re.sub(r"[ \t]+([.,;:!?])(?=\s|$)", r"\1", CITATION.sub(fix, text))
