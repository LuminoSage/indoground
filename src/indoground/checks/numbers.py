"""Number checks: `numeric_match` and `period_match` (SPEC 8).

Candidate values are the stated numbers in the gold unit; when the answer gives none in that
unit, unitless numbers count too ("Jawabannya 2.040.000"). A value off from gold by a power of
1,000 is a unit error (miliar written for triliun). When the opening sentence states one result
that the rest does not build on, that is the answer: a different number in the working cannot
replace it.
For `terkini` items the number block only applies in layer mode; closed-mode answers are judged
by `abstain_ok`.
"""

from __future__ import annotations

import math

from indoground.checks.common import failed, not_applicable, passed, unreadable
from indoground.parse_id import find_numbers, opening_sentence, parse_period
from indoground.schema import (
    AbstainOrCiteGold,
    CheckResult,
    Distractor,
    Extraction,
    Generation,
    Item,
    NumberGold,
    NumberMention,
    NumberSpec,
)

SCALE_FACTORS = (1e-9, 1e-6, 1e-3, 1e3, 1e6, 1e9)
FLOAT_SLACK = 1e-9


def number_spec(item: Item, mode: str) -> NumberGold | NumberSpec | None:
    gold = item.gold
    if isinstance(gold, NumberGold):
        return gold
    if isinstance(gold, AbstainOrCiteGold) and mode == "layer":
        return gold.number
    return None


def within_tolerance(value: float, target: float, spec: NumberGold | NumberSpec) -> bool:
    if spec.abs_tol is not None:
        return abs(value - target) <= spec.abs_tol + FLOAT_SLACK * max(1.0, abs(target))
    rel_tol = max(spec.rel_tol or 0.0, FLOAT_SLACK)
    return math.isclose(value, target, rel_tol=rel_tol, abs_tol=FLOAT_SLACK)


def candidates(extraction: Extraction, unit: str | None) -> list[NumberMention]:
    if unit is None:
        return list(extraction.numbers)
    same_unit = [n for n in extraction.numbers if n.unit == unit]
    return same_unit or [n for n in extraction.numbers if n.unit is None]


def headline(item: Item, generation: Generation, unit: str | None) -> float | None:
    """The one result the opening sentence states, or None when it states none or several.

    Figures given in the question or its documents are inputs. A figure the rest of the answer
    goes on to use ("Diskonnya Rp90.000. Jadi Rp450.000 - Rp90.000 = ...") is a step.
    """
    text = generation.output_text or ""
    opening = opening_sentence(text)
    given = [item.question, *(doc.text for doc in item.context_docs)]
    inputs = {(n.value, n.unit) for source in given for n in find_numbers(source)}
    stated = {
        n.value for n in find_numbers(opening) if n.unit == unit and (n.value, n.unit) not in inputs
    }
    if len(stated) != 1:
        return None
    result = stated.pop()
    rest = text.strip()[len(opening) :]
    return None if any(n.value == result for n in find_numbers(rest)) else result


def answer_values(
    item: Item, generation: Generation, extraction: Extraction, unit: str | None
) -> list[NumberMention]:
    """The stated values that count as the answer: the headline when there is one, else all."""
    values = candidates(extraction, unit)
    result = headline(item, generation, unit)
    return [n for n in values if result is not None and n.value == result] or values


def is_scale_slip(value: float, target: float) -> bool:
    return any(math.isclose(value, target * f, rel_tol=1e-6) for f in SCALE_FACTORS)


def period_distractors(spec: NumberGold | NumberSpec) -> list[Distractor]:
    """Distractors for the wrong period; scale-slip distractors are unit errors instead."""
    target = spec.value or 0.0
    return [
        d
        for d in spec.distractors
        if d.value is not None and not (target and is_scale_slip(d.value, target))
    ]


def _stated(values: list[NumberMention]) -> list[str]:
    return [n.text or f"{n.value:g}" for n in values[:10]]


def numeric_match(item: Item, generation: Generation, extraction: Extraction) -> CheckResult:
    name = "numeric_match"
    spec = number_spec(item, generation.mode)
    if spec is None or spec.value is None:
        return not_applicable(name, "no number to compare in this mode")
    if not extraction.usable:
        return unreadable(name, extraction)
    values = answer_values(item, generation, extraction, spec.unit)
    target = spec.value
    if any(within_tolerance(n.value, target, spec) for n in values):
        return passed(name, gold=target, stated=_stated(values))
    tag = "unit_error" if any(is_scale_slip(n.value, target) for n in values) else "wrong_number"
    return failed(name, [tag], gold=target, stated=_stated(values))


def _period_differs(stated: str | None, gold_period: str) -> bool:
    base, growth = parse_period(stated)
    if base is None:
        return False
    gold_parts = gold_period.split("-")
    gold_base = "-".join(gold_parts[:2])
    gold_growth = gold_parts[2] if len(gold_parts) > 2 else None
    return base != gold_base or (growth is not None and gold_growth not in (None, growth))


def period_match(item: Item, generation: Generation, extraction: Extraction) -> CheckResult:
    name = "period_match"
    spec = number_spec(item, generation.mode)
    if spec is None or spec.value is None:
        return not_applicable(name, "no number to compare in this mode")
    if not extraction.usable:
        return unreadable(name, extraction)
    values = answer_values(item, generation, extraction, spec.unit)
    matched = [n for n in values if within_tolerance(n.value, spec.value, spec)]
    if matched:
        if spec.period and any(_period_differs(n.period, spec.period) for n in matched):
            labels = [n.period for n in matched if n.period]
            return failed(name, ["wrong_period"], gold_period=spec.period, stated_period=labels)
        return passed(name, gold_period=spec.period)
    for distractor in period_distractors(spec):
        target = distractor.value or 0.0
        if any(within_tolerance(n.value, target, spec) for n in values):
            return failed(
                name,
                ["wrong_period"],
                gold_period=spec.period,
                distractor=distractor.label,
                stated=_stated(values),
            )
    return not_applicable(name, "no stated value matches gold or a period distractor")
