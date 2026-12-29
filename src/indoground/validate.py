"""Integrity rules for benchmark items (SPEC 3.5), enforced by `indoground data validate`.

Every problem is reported as an `Issue` naming the item id and the rule, so a failing run says
exactly what to fix. Rule ids starting with `rule<N>` are SPEC 3.5 rule N; the others are the
structural checks listed in SPEC 3.5 under "Also enforced".
"""

from __future__ import annotations

import datetime as dt
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path

from pydantic import ValidationError

from indoground.allowlist import Allowlist
from indoground.checks.registry import CHECK_NAMES
from indoground.io import JsonlError, iter_jsonl
from indoground.schema import (
    CATEGORIES,
    GOLD_TYPES_BY_CATEGORY,
    MODES_BY_CATEGORY,
    AbstainOrCiteGold,
    FactsGold,
    Item,
    LocalDatetimeGold,
    MathSolutionsGold,
    NotAvailableGold,
    NumberGold,
    NumberSpec,
    TimeConversionGold,
)

NEAR_DUPLICATE_JACCARD = 0.9
STALE_DRAFT_DAYS = 14
FIKTIF_MARKER = "(fiktif)"


@dataclass(frozen=True)
class Issue:
    item_id: str
    rule: str
    message: str
    location: str = ""

    def __str__(self) -> str:
        where = f"  ({self.location})" if self.location else ""
        return f"{self.item_id}  [{self.rule}]  {self.message}{where}"


@dataclass(frozen=True)
class LoadedItem:
    item: Item
    path: Path
    line: int

    @property
    def location(self) -> str:
        return f"{self.path.as_posix()}:{self.line}"


@dataclass
class ValidationReport:
    items: list[LoadedItem]
    issues: list[Issue]

    @property
    def ok(self) -> bool:
        return not self.issues


# --- Loading --------------------------------------------------------------------------------


def item_files(path: Path) -> list[Path]:
    if path.is_dir():
        return sorted(path.glob("*.jsonl"))
    return [path]


def load_for_validation(path: Path) -> tuple[list[LoadedItem], list[Issue]]:
    """Parse every line; schema failures become issues instead of exceptions."""
    loaded: list[LoadedItem] = []
    issues: list[Issue] = []
    for file in item_files(path):
        try:
            records = list(iter_jsonl(file))
        except JsonlError as exc:
            issues.append(Issue("?", "schema", str(exc), f"{file.as_posix()}:{exc.line}"))
            continue
        for record in records:
            location = f"{file.as_posix()}:{record.line}"
            item_id = str(record.data.get("id", "?"))
            try:
                item = Item.model_validate(record.data)
            except ValidationError as exc:
                for error in exc.errors():
                    field = ".".join(str(part) for part in error["loc"])
                    issues.append(Issue(item_id, "schema", f"{field}: {error['msg']}", location))
                continue
            loaded.append(LoadedItem(item, file, record.line))
    return loaded, issues


# --- Rules ----------------------------------------------------------------------------------


def _missing_gold_values(item: Item) -> list[str]:
    """Names of gold fields a ready item must fill (SPEC 3.5 rule 2)."""
    gold = item.gold
    missing: list[str] = []
    if isinstance(gold, LocalDatetimeGold):
        missing += [name for name in ("time", "zone") if getattr(gold, name) is None]
    elif isinstance(gold, TimeConversionGold):
        if not gold.targets:
            missing.append("targets")
        for index, target in enumerate(gold.targets or []):
            missing += [
                f"targets[{index}].{name}"
                for name in ("place", "time", "zone")
                if getattr(target, name) is None
            ]
    elif isinstance(gold, NumberGold):
        missing += _missing_number_values(gold, "")
    elif isinstance(gold, MathSolutionsGold):
        if not gold.values:
            missing.append("values")
    elif isinstance(gold, NotAvailableGold):
        if not gold.reason:
            missing.append("reason")
    elif isinstance(gold, FactsGold | AbstainOrCiteGold):
        if not gold.key_facts:
            missing.append("key_facts")
        if not gold.acceptable_domains:
            missing.append("acceptable_domains")
        if isinstance(gold, AbstainOrCiteGold) and gold.number is not None:
            missing += _missing_number_values(gold.number, "number.")
    return missing


def _missing_number_values(spec: NumberGold | NumberSpec, prefix: str) -> list[str]:
    missing = [f"{prefix}{name}" for name in ("value", "unit") if getattr(spec, name) is None]
    missing += [
        f"{prefix}distractors[{index}].value"
        for index, distractor in enumerate(spec.distractors)
        if distractor.value is None
    ]
    return missing


def check_item(item: Item, allowlist: Allowlist) -> list[tuple[str, str]]:
    """Rules that look at one item. Returns (rule, message) pairs."""
    found: list[tuple[str, str]] = []
    if item.status == "retired":
        return []

    # Rule 1: id prefix matches the category (uniqueness is checked across items).
    if not item.id.startswith(item.category + "-"):
        found.append(("rule1-id", f"id prefix does not match category {item.category!r}"))

    # Rule 2: check names exist and modes are supported, for every live item.
    unknown = sorted(set(item.checks) - CHECK_NAMES)
    if unknown:
        found.append(("rule2-checks", f"unknown check names: {', '.join(unknown)}"))
    unsupported = sorted(set(item.modes) - MODES_BY_CATEGORY[item.category])
    if unsupported:
        found.append(
            ("rule2-modes", f"modes not supported by {item.category}: {', '.join(unsupported)}")
        )

    # Rule 2: ready items have complete gold, checks and modes.
    if item.status == "ready":
        missing = _missing_gold_values(item)
        if missing:
            found.append(("rule2-ready", f"ready item has null gold values: {', '.join(missing)}"))
        if not item.checks:
            found.append(("rule2-ready", "ready item has no checks"))
        if not item.modes:
            found.append(("rule2-ready", "ready item has no modes"))

    provenance = item.provenance

    # Rule 3: ready official_source items cite an allowlisted source and are verified by a person.
    if provenance.method == "official_source" and item.status == "ready":
        if not any(allowlist.allows_url(source.url) for source in provenance.sources):
            found.append(("rule3-official-source", "no source on an allowlisted domain"))
        if not provenance.verified_by or provenance.verified_by == "code":
            found.append(("rule3-official-source", "verified_by must name the person who checked"))
        if provenance.verified_on is None:
            found.append(("rule3-official-source", "verified_on is not set"))
        if item.as_of is None:
            found.append(("rule3-official-source", "as_of is not set"))

    # Rule 4: computed (and synthetic) gold comes from code with a named generator.
    if provenance.method in ("computed", "synthetic"):
        if provenance.verified_by != "code":
            found.append(("rule4-computed", f"{provenance.method} items need verified_by: code"))
        if not provenance.generator:
            found.append(("rule4-computed", f"{provenance.method} items need a generator"))

    # Rule 5: synthetic context is marked fictional.
    if provenance.method == "synthetic":
        if not item.context_docs:
            found.append(("rule5-synthetic", "synthetic items need context docs"))
        for doc in item.context_docs:
            if not doc.synthetic:
                found.append(("rule5-synthetic", f"context doc {doc.doc_id} is not synthetic"))
            if FIKTIF_MARKER not in doc.text:
                message = f"context doc {doc.doc_id} does not name a (fiktif) company"
                found.append(("rule5-synthetic", message))
        if FIKTIF_MARKER not in item.question:
            found.append(("rule5-synthetic", "question does not name a (fiktif) company"))

    # Rule 6: plain-text format items must check for LaTeX.
    if item.category == "format" and item.channel == "plain_text" and "no_latex" not in item.checks:
        found.append(("rule6-plain-text-latex", "plain_text format items need the no_latex check"))

    # Also enforced: gold type fits the category.
    if item.gold.type not in GOLD_TYPES_BY_CATEGORY[item.category]:
        allowed = ", ".join(sorted(GOLD_TYPES_BY_CATEGORY[item.category]))
        found.append(
            ("category-gold-type", f"gold type {item.gold.type!r} not allowed; use {allowed}")
        )

    # Also enforced: context mode needs context docs.
    if "context" in item.modes and not item.context_docs:
        found.append(("context-docs", "context mode needs at least one context doc"))

    # Also enforced: drafts say what is left to do.
    if item.status == "draft" and not item.todo:
        found.append(("draft-todo", "draft items need a todo naming the source to check"))

    return found


def check_stale_draft(item: Item, today: dt.date) -> str | None:
    """Rule 8 (strict only): drafts may not sit for more than 14 days."""
    if item.status != "draft":
        return None
    if item.created_on is None:
        return "draft has no created_on, so its age is unknown; set created_on"
    age = (today - item.created_on).days
    if age > STALE_DRAFT_DAYS:
        return f"draft is {age} days old (limit {STALE_DRAFT_DAYS}); finish or retire it"
    return None


_NON_WORD = re.compile(r"[^\w]+", re.UNICODE)


def normalize_question(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    return _NON_WORD.sub(" ", text).strip()


def jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def find_near_duplicates(items: Iterable[Item]) -> list[tuple[Item, Item, float]]:
    """Rule 7: pairs whose normalized questions match or whose token Jaccard exceeds 0.9."""
    # Keyed by position, not id: duplicate ids are reported by rule 1 and must not look alike here.
    prepared = [
        (item, norm, set(norm.split()))
        for item in items
        if item.status != "retired"
        for norm in [normalize_question(item.question)]
    ]
    pairs = []
    for (a, norm_a, tokens_a), (b, norm_b, tokens_b) in combinations(prepared, 2):
        score = 1.0 if norm_a == norm_b else jaccard(tokens_a, tokens_b)
        if norm_a == norm_b or score > NEAR_DUPLICATE_JACCARD:
            pairs.append((a, b, score))
    return pairs


# --- Entry point ----------------------------------------------------------------------------


def validate_path(
    path: Path,
    allowlist: Allowlist,
    *,
    strict: bool = False,
    today: dt.date | None = None,
) -> ValidationReport:
    today = today or dt.date.today()
    loaded, issues = load_for_validation(path)

    first_seen: dict[str, LoadedItem] = {}
    for entry in loaded:
        item = entry.item

        # Rule 1: ids are unique across all files.
        previous = first_seen.setdefault(item.id, entry)
        if previous is not entry:
            issues.append(
                Issue(
                    item.id,
                    "rule1-id",
                    f"duplicate id, first at {previous.location}",
                    entry.location,
                )
            )

        # Also enforced: each item lives in its category's file.
        stem = entry.path.stem
        if stem in CATEGORIES and stem != item.category:
            issues.append(
                Issue(
                    item.id,
                    "file-category",
                    f"category {item.category!r} item in {entry.path.name}",
                    entry.location,
                )
            )

        for rule, message in check_item(item, allowlist):
            issues.append(Issue(item.id, rule, message, entry.location))

        if strict:
            stale = check_stale_draft(item, today)
            if stale:
                issues.append(Issue(item.id, "rule8-stale-draft", stale, entry.location))

    locations = {entry.item.id: entry.location for entry in loaded}
    for a, b, score in find_near_duplicates(entry.item for entry in loaded):
        issues.append(
            Issue(
                a.id,
                "rule7-near-duplicate",
                f"question too similar to {b.id} (Jaccard {score:.2f})",
                locations[a.id],
            )
        )

    return ValidationReport(items=loaded, issues=issues)
