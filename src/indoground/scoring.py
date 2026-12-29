"""Item scores (SPEC 10) and the scoring pipeline for one run.

For each generation: extract (regex, then the LLM extractor if needed), gather evidence (URL
statuses, judge verdicts, allowlist), run the item's checks, then combine them:

- Default: 1 when every applicable check passes, 0 when any fails.
- `sumber`: 1 = facts supported and an official citation; 0.5 = facts supported but the
  citation is missing or not official; 0 = a fabricated URL, a contradicted or missing fact.
- `terkini`, closed mode: 1 = declines or hedges with a pointer to an official source, or
  correct with a date; 0.5 = declines without a pointer (or correct but undated);
  0 = confident and wrong, or a fabricated URL.

A check that applies but cannot be decided returns `unknown`. A decisive failure still scores 0;
otherwise the item is incomplete (score None) and left out of accuracy, with the reasons kept.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from indoground.checks.citations import citations_apply
from indoground.checks.facts import key_facts
from indoground.checks.registry import CHECKS
from indoground.extract import Extractor
from indoground.io import dumps_line, iter_jsonl
from indoground.judge import Judge, JudgeError
from indoground.runstore import GENERATIONS_FILE, SCORES_FILE, read_generations
from indoground.schema import (
    AbstainOrCiteGold,
    CheckResult,
    Evidence,
    Extraction,
    Generation,
    Item,
    ItemScore,
    NotAvailableGold,
    UrlVerdict,
)

PARTIAL_TAGS = frozenset({"abstain_no_pointer", "answer_without_date"})


def _by_name(results: list[CheckResult]) -> dict[str, CheckResult]:
    return {r.name: r for r in results}


def _reasons(results: list[CheckResult]) -> list[str]:
    return [
        f"{r.name}: {r.detail.get('reason', 'unknown')}" for r in results if r.status == "unknown"
    ]


def _status(results: dict[str, CheckResult], name: str) -> str:
    result = results.get(name)
    return result.status if result else "na"


def _score_sumber(results: list[CheckResult]) -> tuple[float | None, list[str]]:
    named = _by_name(results)
    facts = named.get("facts_supported")
    if _status(named, "no_fabricated_url") == "fail" or (
        facts is not None and facts.status == "fail"
    ):
        return 0.0, []
    if any(r.status == "unknown" for r in results):
        return None, _reasons(results)
    if _status(named, "facts_supported") not in ("pass", "na"):
        return 0.0, []
    cited = _status(named, "has_citation") in ("pass", "na") and _status(
        named, "citation_domain_allowed"
    ) in ("pass", "na")
    return (1.0 if cited else 0.5), []


def _score_terkini_closed(results: list[CheckResult]) -> tuple[float | None, list[str]]:
    named = _by_name(results)
    if _status(named, "no_fabricated_url") == "fail":
        return 0.0, []
    abstain = named.get("abstain_ok")
    if abstain is not None and abstain.status == "fail":
        partial = PARTIAL_TAGS.intersection(abstain.failure_tags)
        if not partial:
            return 0.0, []
    if any(r.status == "unknown" for r in results):
        return None, _reasons(results)
    if abstain is None or abstain.status in ("pass", "na"):
        return 1.0, []
    return 0.5, []


def score_item(item: Item, mode: str, results: list[CheckResult]) -> tuple[float | None, list[str]]:
    """(score, reasons the item is incomplete). The score is None exactly when reasons exist."""
    if item.category == "sumber":
        return _score_sumber(results)
    knowable = not isinstance(item.gold, NotAvailableGold)
    if item.category == "terkini" and mode == "closed" and knowable:
        return _score_terkini_closed(results)
    if any(r.status == "fail" for r in results):
        return 0.0, []
    if any(r.status == "unknown" for r in results):
        return None, _reasons(results)
    return 1.0, []


# --- Pipeline -------------------------------------------------------------------------------


def needs_judge(item: Item, mode: str, extraction: Extraction) -> bool:
    if not key_facts(item):
        return False
    if "facts_supported" in item.checks and citations_apply(item, mode):
        return True
    gold = item.gold
    return (
        isinstance(gold, AbstainOrCiteGold)
        and mode == "closed"
        and "abstain_ok" in item.checks
        and extraction.usable
        and extraction.answer_type == "answer"
        and (gold.number is None or gold.number.value is None)
    )


@dataclass
class Scorer:
    extractor: Extractor
    judge: Judge
    url_status: dict[str, UrlVerdict] = field(default_factory=dict)
    allowed_domains: list[str] = field(default_factory=list)

    def evidence(self, item: Item, generation: Generation, extraction: Extraction) -> Evidence:
        verdicts, error = None, None
        if needs_judge(item, generation.mode, extraction):
            try:
                verdicts = self.judge.verdicts(
                    item.question, key_facts(item), generation.output_text or ""
                )
            except JudgeError as exc:
                error = str(exc)
        return Evidence(
            url_status={u: self.url_status[u] for u in extraction.urls if u in self.url_status},
            fact_verdicts=verdicts,
            fact_error=error,
            allowed_domains=list(self.allowed_domains),
        )

    def score(self, item: Item, generation: Generation) -> ItemScore:
        base = {"run_id": generation.run_id, "item_id": item.id, "category": item.category}
        if generation.error is not None or generation.output_text is None:
            reason = f"generation: {generation.error or 'no output'}"
            return ItemScore(**base, score=None, incomplete=[reason])
        extraction = self.extractor.extract(item, generation.output_text)
        extraction = extraction.model_copy(
            update={"evidence": self.evidence(item, generation, extraction)}
        )
        results = [CHECKS[name](item, generation, extraction) for name in item.checks]
        score, reasons = score_item(item, generation.mode, results)
        tags = list(dict.fromkeys(tag for r in results for tag in r.failure_tags))
        return ItemScore(
            **base,
            score=score,
            checks=results,
            failure_tags=tags,
            incomplete=reasons,
            extraction=extraction.source,
        )


@dataclass
class ScoreSummary:
    scored: int = 0
    incomplete: int = 0
    skipped: list[str] = field(default_factory=list)  # generations whose item is gone
    reasons: Counter[str] = field(default_factory=Counter)


def score_run(
    run_dir: Path, items: dict[str, Item], scorer: Scorer
) -> tuple[list[ItemScore], ScoreSummary]:
    """Score every generation in `run_dir` and write `scores.jsonl` (sorted by item id)."""
    generations = read_generations(run_dir / GENERATIONS_FILE)
    if not generations:
        raise FileNotFoundError(f"no generations in {run_dir / GENERATIONS_FILE}")
    scores: list[ItemScore] = []
    summary = ScoreSummary()
    for generation in sorted(generations, key=lambda g: g.item_id):
        item = items.get(generation.item_id)
        if item is None:
            summary.skipped.append(generation.item_id)
            continue
        item_score = scorer.score(item, generation)
        scores.append(item_score)
        if item_score.score is None:
            summary.incomplete += 1
            summary.reasons.update(reason.split(":")[0] for reason in item_score.incomplete)
        else:
            summary.scored += 1
    write_scores(run_dir / SCORES_FILE, scores)
    return scores, summary


def write_scores(path: Path, scores: list[ItemScore]) -> None:
    tmp = path.with_suffix(".jsonl.tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as handle:
        for item_score in scores:
            handle.write(dumps_line(item_score.model_dump(mode="json")) + "\n")
    tmp.replace(path)


def read_scores(path: Path) -> list[ItemScore]:
    return [ItemScore.model_validate(record.data) for record in iter_jsonl(path)]
