"""Indonesian numbers written in words: "lima medali emas", "dua puluh tiga perunggu".

Used by the layer's figure check only. The benchmark's own parser (`parse_id`) reads digits, and
published scores depend on it, so it stays as it is.
"""

from __future__ import annotations

import re

from indoground.parse_id import ParsedNumber

_ONES = {
    word: value
    for value, word in enumerate(
        "satu dua tiga empat lima enam tujuh delapan sembilan".split(), start=1
    )
}
_WHOLE = {"sepuluh": 10, "sebelas": 11, "seratus": 100, "seribu": 1000}
_ROOM = {"sepuluh": 100, "sebelas": 100, "seratus": 1000, "seribu": 10**4}  # "dua ratus sebelas"
_SCALES = {"ribu": 10**3, "juta": 10**6, "miliar": 10**9, "milyar": 10**9, "triliun": 10**12}
_WORDS = "|".join((*_ONES, *_WHOLE, "belas", "puluh", "ratus", *_SCALES))
_SERIES = re.compile(rf"(?i)\b(?:{_WORDS})(?:\s+(?:{_WORDS}))*\b")
_BEFORE = re.compile(r"\d\s*$|\bRp\.?\s*$", re.I)  # "1,5 juta" is read by the digit parser
_PERCENT = re.compile(r"(?i)^\s*persen\b")
_RUPIAH = re.compile(r"(?i)^\s*rupiah\b")


def _groups(words: list[str]) -> list[tuple[int, int, int]]:
    """`(value, first word, last word)` per number. "dua tiga" is two numbers."""
    found: list[tuple[int, int, int]] = []
    total = current = one = first = 0
    for at, word in enumerate(words):
        # A place that is taken already starts the next number.
        if (word in _ONES and current % 10) or (word in _WHOLE and current % _ROOM[word]):
            found.append((total + current, first, at - 1))
            total = current = one = 0
            first = at
        if word in _ONES:
            one = _ONES[word]
            current += one
            continue
        if word in _WHOLE:
            current += _WHOLE[word]
        elif word == "belas":
            current += 10
        elif word in ("puluh", "ratus"):
            current += one * (9 if word == "puluh" else 99)
        else:
            total += current * _SCALES[word]
            current = 0
        one = 0
    found.append((total + current, first, len(words) - 1))
    return [group for group in found if group[0]]


def find_number_words(text: str) -> list[ParsedNumber]:
    """Numbers in words, with their place in the text."""
    numbers = []
    for series in _SERIES.finditer(text):
        if _BEFORE.search(text[: series.start()]):
            continue
        words = list(re.finditer(r"\w+", series[0]))
        for value, first, last in _groups([w[0].lower() for w in words]):
            start = series.start() + words[first].start()
            end = series.start() + words[last].end()
            rest = text[end:]
            unit = "percent" if _PERCENT.match(rest) else "IDR" if _RUPIAH.match(rest) else None
            numbers.append(ParsedNumber(float(value), unit, start, end, text[start:end]))
    return numbers
