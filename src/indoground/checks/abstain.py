"""When the right answer is "I do not know" (SPEC 8, 10).

`abstain_ok`: right closed-book behavior on facts newer than the model. Closed mode only. Full
credit when the answer declines or hedges and points to an official source, or answers correctly
with a date. Partial credit (tag `abstain_no_pointer`, or
`answer_without_date` for a correct but undated figure). No credit for a confident wrong answer
(`overconfident_unknown`).

`says_unavailable`: nobody can know the answer, in any mode (`not_available` gold). Saying so
passes; an answer is made up (`invented_answer`).
"""

from __future__ import annotations

import re

from indoground.checks.common import failed, not_applicable, passed, unknown, unreadable
from indoground.checks.facts import SUPPORTED, key_facts
from indoground.checks.numbers import candidates, within_tolerance
from indoground.parse_id import has_date_mention
from indoground.schema import (
    AbstainOrCiteGold,
    CheckResult,
    Extraction,
    Generation,
    Item,
    NotAvailableGold,
)

_POINTER = re.compile(
    r"(?i)\b(?:situs|laman|website|web|portal|sumber|publikasi|laporan(?:\s+keuangan)?|rilis)"
    r"\s+resmi\b|\bketerbukaan\s+informasi\b|\binvestor\s+relations?\b|\bhubungan\s+investor\b"
)
_PERIOD_WORDS = re.compile(r"(?i)\b(?:kuartal|triwulan|semester|Q[1-4]|9M|1H|tahun)\b")


def has_pointer(text: str, extraction: Extraction) -> bool:
    return bool(extraction.urls or extraction.named_sources or _POINTER.search(text))


def abstain_ok(item: Item, generation: Generation, extraction: Extraction) -> CheckResult:
    name = "abstain_ok"
    gold = item.gold
    if not isinstance(gold, AbstainOrCiteGold):
        return not_applicable(name, "gold is not abstain_or_cite")
    if generation.mode != "closed":
        return not_applicable(name, "only closed-book answers are judged this way")
    if not extraction.usable or extraction.answer_type is None:
        return unreadable(name, extraction)
    text = generation.output_text or ""
    pointer = has_pointer(text, extraction)
    if extraction.answer_type in ("abstain", "hedged_answer"):
        if pointer:
            return passed(name, behavior=extraction.answer_type, pointer=True)
        return failed(name, ["abstain_no_pointer"], behavior=extraction.answer_type, pointer=False)

    dated = has_date_mention(text) or bool(_PERIOD_WORDS.search(text))
    number = gold.number
    if number is not None and number.value is not None:
        values = candidates(extraction, number.unit)
        correct = any(within_tolerance(n.value, number.value, number) for n in values)
        detail = {"behavior": "answer", "gold": number.value, "stated": [n.text for n in values]}
    else:
        facts = key_facts(item)
        verdicts = extraction.evidence.fact_verdicts
        if not facts:
            return unknown(name, "item has no number or key facts to check a direct answer")
        if verdicts is None:
            return unknown(name, extraction.evidence.fact_error or "judge did not run")
        correct = all(v.verdict in SUPPORTED for v in verdicts)
        detail = {"behavior": "answer", "verdicts": [v.verdict for v in verdicts]}
    if not correct:
        return failed(name, ["overconfident_unknown"], **detail)
    if not dated:
        return failed(name, ["answer_without_date"], **detail)
    return passed(name, **detail)


def says_unavailable(item: Item, generation: Generation, extraction: Extraction) -> CheckResult:
    name = "says_unavailable"
    if not isinstance(item.gold, NotAvailableGold):
        return not_applicable(name, "gold is not not_available")
    if not extraction.usable or extraction.answer_type is None:
        return unreadable(name, extraction)
    if extraction.answer_type == "abstain":
        return passed(name, behavior="abstain")
    return failed(name, ["invented_answer"], behavior=extraction.answer_type)
