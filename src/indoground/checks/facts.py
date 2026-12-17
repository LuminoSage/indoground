"""`facts_supported`: every gold key fact is stated or entailed by the answer (SPEC 8, 9).

The verdicts come from the judge, run by the scorer before checks (`evidence.fact_verdicts`).
For `terkini` items this applies in layer mode; closed mode is judged by `abstain_ok`.
"""

from __future__ import annotations

from indoground.checks.citations import citations_apply
from indoground.checks.common import failed, not_applicable, passed, unknown
from indoground.schema import (
    AbstainOrCiteGold,
    CheckResult,
    Extraction,
    FactsGold,
    FactVerdict,
    Generation,
    Item,
)

SUPPORTED = ("stated", "entailed")


def key_facts(item: Item) -> list[str]:
    gold = item.gold
    if isinstance(gold, FactsGold | AbstainOrCiteGold):
        return list(gold.key_facts or [])
    return []


def verdict_tags(verdicts: list[FactVerdict]) -> list[str]:
    tags = []
    if any(v.verdict == "contradicted" for v in verdicts):
        tags.append("contradicts_fact")
    if any(v.verdict == "missing" for v in verdicts):
        tags.append("missing_fact")
    return tags


def facts_supported(item: Item, generation: Generation, extraction: Extraction) -> CheckResult:
    name = "facts_supported"
    if not citations_apply(item, generation.mode):
        return not_applicable(name, "facts are judged by abstain_ok in this mode")
    facts = key_facts(item)
    if not facts:
        return not_applicable(name, "no key facts")
    verdicts = extraction.evidence.fact_verdicts
    if verdicts is None:
        return unknown(name, extraction.evidence.fact_error or "judge did not run")
    detail = {"verdicts": [v.model_dump() for v in verdicts]}
    tags = verdict_tags(verdicts)
    if tags:
        return failed(name, tags, **detail)
    return passed(name, **detail)
