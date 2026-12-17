"""`math_values_match`: the stated solution set equals the gold set (SPEC 8)."""

from __future__ import annotations

from indoground.checks.common import failed, not_applicable, passed, unreadable
from indoground.schema import CheckResult, Extraction, Generation, Item, MathSolutionsGold


def _covers(left: list[float], right: list[float], tol: float) -> bool:
    return all(any(abs(a - b) <= tol for b in right) for a in left)


def math_values_match(item: Item, generation: Generation, extraction: Extraction) -> CheckResult:
    name = "math_values_match"
    gold = item.gold
    if not isinstance(gold, MathSolutionsGold) or gold.values is None:
        return not_applicable(name, "gold is not a solution set")
    if not extraction.usable:
        return unreadable(name, extraction)
    stated = extraction.math_values
    tol = gold.abs_tol + 1e-9
    detail = {"gold": sorted(gold.values), "stated": stated}
    if _covers(gold.values, stated, tol) and _covers(stated, gold.values, tol):
        return passed(name, **detail)
    return failed(name, ["wrong_math"], **detail)
