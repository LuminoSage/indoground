"""The category files under `data/items/`: loading, seed import, generated items and stats.

Each command owns a well-defined set of items and leaves every other item untouched:
`import_seed` only adds seeds whose id is new, and `replace_generated` only rewrites items whose
`provenance.generator` is the generator being run.
"""

from __future__ import annotations

import datetime as dt
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from indoground.io import read_items, write_items
from indoground.schema import CATEGORIES, Item


class ItemStoreError(ValueError):
    pass


def category_file(items_dir: Path, category: str) -> Path:
    return items_dir / f"{category}.jsonl"


def load_category(items_dir: Path, category: str) -> list[Item]:
    path = category_file(items_dir, category)
    return read_items(path) if path.exists() else []


def load_all(items_dir: Path) -> dict[str, list[Item]]:
    return {category: load_category(items_dir, category) for category in CATEGORIES}


def save_category(items_dir: Path, category: str, items: list[Item]) -> None:
    wrong = [item.id for item in items if item.category != category]
    if wrong:
        raise ItemStoreError(f"{category}.jsonl would hold other categories: {', '.join(wrong)}")
    write_items(category_file(items_dir, category), items)


@dataclass
class ImportReport:
    added: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


def import_seed(seed_file: Path, items_dir: Path, today: dt.date) -> ImportReport:
    """Add seed items whose id is not in `items_dir` yet. Existing items are never overwritten."""
    seeds = read_items(seed_file)
    store = load_all(items_dir)
    existing = {item.id for items in store.values() for item in items}
    report = ImportReport()
    touched: set[str] = set()
    for seed in seeds:
        if seed.id in existing:
            report.skipped.append(seed.id)
            continue
        if seed.status == "draft" and seed.created_on is None:
            seed = seed.model_copy(update={"created_on": today})
        store[seed.category].append(seed)
        existing.add(seed.id)
        report.added.append(seed.id)
        touched.add(seed.category)
    for category in sorted(touched):
        save_category(items_dir, category, store[category])
    return report


@dataclass
class GenerateReport:
    generator: str
    written: int
    removed: int


def replace_generated(items_dir: Path, generator: str, items: list[Item]) -> GenerateReport:
    """Swap the items made by `generator` for `items`. Hand-written and seed items stay as is."""
    wrong = [item.id for item in items if item.provenance.generator != generator]
    if wrong:
        raise ItemStoreError(f"items not made by {generator}: {', '.join(wrong)}")
    ids = [item.id for item in items]
    if len(ids) != len(set(ids)):
        raise ItemStoreError(f"{generator} produced duplicate ids")

    store = load_all(items_dir)
    removed = 0
    for category in CATEGORIES:
        kept = [item for item in store[category] if item.provenance.generator != generator]
        removed += len(store[category]) - len(kept)
        store[category] = kept

    taken = {item.id for kept in store.values() for item in kept}
    clashes = sorted(set(ids) & taken)
    if clashes:
        raise ItemStoreError(f"{generator} ids already used by other items: {', '.join(clashes)}")

    touched = {item.category for item in items}
    for item in items:
        store[item.category].append(item)
    for category in CATEGORIES:
        if category in touched or category_file(items_dir, category).exists():
            save_category(items_dir, category, store[category])
    return GenerateReport(generator=generator, written=len(items), removed=removed)


@dataclass
class Stats:
    total: int
    by_category: Counter[str]
    by_status: Counter[str]
    by_method: Counter[str]
    by_channel: Counter[str]
    by_tag: Counter[str]
    by_generator: Counter[str]
    by_category_method: Counter[tuple[str, str]]


def compute_stats(items: list[Item]) -> Stats:
    return Stats(
        total=len(items),
        by_category=Counter(item.category for item in items),
        by_status=Counter(item.status for item in items),
        by_method=Counter(item.provenance.method for item in items),
        by_channel=Counter(item.channel for item in items),
        by_tag=Counter(tag for item in items for tag in item.tags),
        by_generator=Counter(item.provenance.generator or "(hand-written)" for item in items),
        by_category_method=Counter((item.category, item.provenance.method) for item in items),
    )
