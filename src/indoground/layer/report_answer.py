"""What an answer about a company's report has to say (layer 0.3, SPEC 11 steps 4 and 6).

After the reports are read there are three cases, and each has its own rules for the prompt, the
check of the answer and, when the model does not manage it twice, the words the layer writes itself:

- solved: the answer gives the calculated figure, with the right direction of a change;
- gap: the reports were read to the end and do not settle it. The answer says so, and gives no
  other figure than the ones in the report;
- open: something was not clear. The model works it out, shows the sum, and the figure check
  follows it.
"""

from __future__ import annotations

import re

from indoground.layer.formatter import latex_to_text
from indoground.layer.period import Calculation, PeriodRequest, check_period
from indoground.layer.report_periods import find_report_periods
from indoground.layer.sums import Gap, asked_for
from indoground.parse_id import find_numbers, normalize_text

Outcome = Calculation | Gap | None

_NOT_THERE = re.compile(
    r"(?i)\b(?:tidak|belum|nggak|enggak|tak)\s+(?:\w+\s+){0,3}?(?:ditemukan|menemukan|tersedia|ada"
    r"|memuat|menyebut(?:kan)?|disebut(?:kan)?|mencantumkan|tercantum|dicantumkan|tertulis|cukup"
    r"|bisa|dapat|diketahui|dirinci)\b"
)
_UP = re.compile(r"(?i)\b(?:naik|meningkat|tumbuh|bertambah|kenaikan|peningkatan|pertumbuhan)\b")
_DOWN = re.compile(r"(?i)\b(?:turun|menurun|berkurang|penurunan|merosot|anjlok|minus)\b")
_SAME = 0.005


def check_answer(answer: str, request: PeriodRequest, outcome: Outcome) -> list[str]:
    """What is wrong with an answer, in words the model can act on."""
    text = normalize_text(latex_to_text(answer))
    if isinstance(outcome, Calculation):
        return check_period(answer, request, outcome) or _direction(text, outcome)
    if isinstance(outcome, Gap):
        return _claims_too_much(text, request, outcome)
    stated = {(p.code, p.year) for p in find_report_periods(text) if p.year}
    if stated and request.period not in stated:
        return [f"Pertanyaan meminta {request.name}, tetapi jawaban memakai periode lain."]
    return []


def _direction(text: str, calculation: Calculation) -> list[str]:
    """ "naik 8%" for a fall of 8%. Only an answer that never says the right word is wrong."""
    if calculation.unit != "percent" or not calculation.result:
        return []
    right, wrong = (_UP, _DOWN) if calculation.result > 0 else (_DOWN, _UP)
    negative = any(n.unit == "percent" and n.value < 0 for n in find_numbers(text))
    if right.search(text) or not wrong.search(text) or (calculation.result < 0 and negative):
        return []
    return [f"Arah perubahannya salah. Hasil hitungan: {calculation.result_text}."]


def _claims_too_much(text: str, request: PeriodRequest, gap: Gap) -> list[str]:
    problems = []
    if not _NOT_THERE.search(text):
        problems.append(
            f"Sumber tidak cukup untuk menjawab {asked_for(request)}. Katakan itu dengan jelas."
        )
    allowed = [float(value) for value in gap.values]
    for number in find_numbers(text, [(p.start, p.end) for p in find_report_periods(text)]):
        known = any(abs(number.value - v) <= _SAME * v for v in allowed)
        if number.unit in ("IDR", "percent") and not known:
            problems.append(f"Angka ini tidak ada di sumber: {number.text.strip()}. Hapus.")
    return problems


def own_words(request: PeriodRequest, outcome: Calculation | Gap) -> str:
    """The answer of the layer itself, for a model that gets it wrong twice."""
    asked = asked_for(request)
    if isinstance(outcome, Calculation):
        marks = "".join(f"[{n}]" for n in outcome.sources)
        first = f"{asked[0].upper()}{asked[1:]}: {outcome.result_text} {marks}."
        return "\n".join([first, "", "Hitungannya:", *(f"- {line}" for line in outcome.lines)])
    lines = [f"Maaf, {asked} tidak ditemukan di sumber yang tersedia."]
    if outcome.values:
        lines.append(f"{outcome.lines[0]}.")
    return "\n".join(lines)
