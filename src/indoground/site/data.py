"""What the results site shows, worked out from published runs (SPEC 13).

Runs are put in groups, and only runs of one group are ever shown next to each other:

- `new`: the 70 held-out questions. The layer was never tuned on them.
- `first`: the 161 questions that were in view while the layer was built.
- `alone`: the same 161 questions in the closed and context runs, without the layer's code path.
  There, saying "I don't know" to a recent fact earns points. In layer runs it does not, because
  the model was given sources. So the two kinds of run are never in one table.

Models of different size or compression (`words.MODEL_SETS`) are kept apart inside a group.

A run answers for the question files its manifest names. If those files have changed since, the
answers would stand next to other questions, so the build stops.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from indoground.compare import MADE_UP, REAL, build_comparison, company_groups
from indoground.io import sha256_file
from indoground.labels import number_text
from indoground.report import RunData, load_run
from indoground.runner import load_items
from indoground.runstore import GENERATIONS_FILE, MANIFEST_FILE, SCORES_FILE, read_generations
from indoground.schema import (
    CATEGORIES,
    AbstainOrCiteGold,
    FactsGold,
    Generation,
    Item,
    ItemScore,
    LocalDatetimeGold,
    MathSolutionsGold,
    NotAvailableGold,
    RunManifest,
    TimeConversionGold,
)
from indoground.site import words
from indoground.site.trace import steps
from indoground.stats import Estimate, bootstrap_macro, bootstrap_mean

BASELINE = "base"


class SiteError(ValueError):
    pass


@dataclass(frozen=True)
class Group:
    id: str
    name: str
    note: str
    questions: str  # "new" or "first": which question set
    layer: bool  # whether its runs are layer runs


GROUPS = (
    Group(
        "new",
        "New questions",
        "Written after layer 0.1 and before layer 0.2. The layer was never tuned on them, so this "
        "is the fair test.",
        "new",
        True,
    ),
    Group(
        "first",
        "First questions",
        "In view while the layer was built. High scores here show that its parts work, not how it "
        "does on other questions. “No layer” gets 0% for recent facts by design: only a sourced "
        "answer counts here, and a model alone cannot give one.",
        "first",
        True,
    ),
    Group(
        "alone",
        "Models alone",
        "The first questions, asked without any layer. For recent facts, saying “I don't know” and "
        "naming an official place to check is the right answer here. Do not compare that column "
        "with the runs above.",
        "first",
        False,
    ),
)


@dataclass
class SiteRun:
    data: RunData
    manifest: RunManifest
    generations: dict[str, Generation]
    release: str  # the folder in results/, such as v0.2-layer
    group: Group

    @property
    def run_id(self) -> str:
        return self.data.run_id

    @property
    def setup(self) -> str:
        return self.data.setup or self.data.mode


# --- Loading --------------------------------------------------------------------------------


def find_runs(folders: Iterable[Path]) -> list[Path]:
    """Every scored run in these folders; a folder may be a run or hold runs."""
    found = set()
    for folder in folders:
        if not folder.is_dir():
            raise SiteError(f"no folder {folder}")
        found |= {path.parent for path in folder.rglob(SCORES_FILE)}
    if not found:
        raise SiteError("no scored runs in " + ", ".join(str(folder) for folder in folders))
    return sorted(found, key=lambda path: path.name)


def _question_set(manifest: RunManifest, items_dir: Path, heldout_dir: Path) -> str:
    sets = set()
    for name, digest in manifest.items_file_hashes.items():
        path = Path(name)
        kind, folder = (
            ("new", heldout_dir) if path.parent.name == heldout_dir.name else ("first", items_dir)
        )
        if not (folder / path.name).is_file() or sha256_file(folder / path.name) != digest:
            raise SiteError(f"{manifest.run_id} answered another version of {name}")
        sets.add(kind)
    if len(sets) != 1:
        raise SiteError(f"{manifest.run_id} does not say which one set of questions it answered")
    return sets.pop()


def load_site_run(folder: Path, items_dir: Path, heldout_dir: Path) -> SiteRun:
    manifest = RunManifest.model_validate_json((folder / MANIFEST_FILE).read_text("utf-8"))
    questions, layer = _question_set(manifest, items_dir, heldout_dir), manifest.mode == "layer"
    group = next((g for g in GROUPS if (g.questions, g.layer) == (questions, layer)), None)
    if group is None:
        raise SiteError(
            f"{folder.name}: the site has no place for {manifest.mode} runs of this set"
        )
    run = SiteRun(
        load_run(folder.parent, folder.name),
        manifest,
        {g.item_id: g for g in read_generations(folder / GENERATIONS_FILE)},
        folder.parent.name,
        group,
    )
    unknown = [
        name
        for name, known in [
            (run.data.system_id, words.SYSTEM_NAMES),
            (run.setup, words.SETUP_NAMES),
            *((tag, words.PROBLEM_NAMES) for s in run.data.scores for tag in s.failure_tags),
            *((c.name, words.CHECK_NAMES) for s in run.data.scores for c in s.checks),
        ]
        if name not in known
    ]
    if unknown:
        raise SiteError(f"{folder.name}: no name in site/words.py for {', '.join(set(unknown))}")
    return run


# --- Questions ------------------------------------------------------------------------------


def right_answer(item: Item) -> dict[str, Any]:
    """The gold answer in words, and the figures that are often mistaken for it."""
    gold = item.gold
    if isinstance(gold, LocalDatetimeGold):
        day = f"{gold.date.day} {gold.date:%B %Y}, " if gold.date else ""
        return {"answer": [f"{day}{gold.time} {gold.zone}"], "not": []}
    if isinstance(gold, TimeConversionGold):
        times = [f"{t.time} {t.zone}" for t in gold.targets or []]
        places = [t.place for t in gold.targets or []]
        pairs = zip(places, times, strict=True)
        return {"answer": [f"{p}: {t}" if p else t for p, t in pairs], "not": []}
    if isinstance(gold, MathSolutionsGold):
        return {"answer": [number_text(value, None) for value in gold.values or []], "not": []}
    if isinstance(gold, NotAvailableGold):
        return {"answer": [f"Nobody can know this. {gold.reason or ''}".strip()], "not": []}
    if isinstance(gold, FactsGold | AbstainOrCiteGold):
        return {"answer": list(gold.key_facts or []), "not": []}
    mistakes = [
        f"{number_text(d.value, gold.unit)}: {d.label}"
        for d in gold.distractors
        if d.value is not None
    ]
    return {"answer": [number_text(gold.value, gold.unit)], "not": mistakes}


def question_detail(item: Item) -> dict[str, Any]:
    return {
        "question": item.question,
        "channel": item.channel,
        "now_utc": f"{item.now_utc:%Y-%m-%dT%H:%MZ}" if item.now_utc else None,
        "right": right_answer(item),
        "as_of": item.as_of.isoformat() if item.as_of else None,
        "verified_by": item.provenance.verified_by,
        "sources": [
            {"title": s.title, "publisher": s.publisher, "url": s.url, "where": s.locator}
            for s in item.provenance.sources
        ],
        "documents": [
            {"title": d.title, "publisher": d.publisher, "text": d.text, "made_up": d.synthetic}
            for d in item.context_docs
        ],
    }


# --- Numbers --------------------------------------------------------------------------------


def _numbers(estimate: Estimate | None) -> dict[str, float | int] | None:
    if estimate is None:
        return None
    found = {"value": estimate.value, "low": estimate.low, "high": estimate.high}
    return {name: round(number, 6) for name, number in found.items()} | {"n": estimate.n}


def run_row(run: SiteRun, companies: Mapping[str, str]) -> dict[str, Any]:
    """Accuracy per category with its interval, the same figures as `indoground report`."""
    scores: dict[str, dict[str, float]] = {category: {} for category in CATEGORIES}
    for score in run.data.scores:
        if score.score is not None:
            scores[score.category][score.item_id] = score.score
    values = {category: list(found.values()) for category, found in scores.items() if found}
    parts = {
        kind: _numbers(
            bootstrap_mean([v for i, v in scores["periode"].items() if companies.get(i) == name])
        )
        for kind, name in (("real", REAL), ("made_up", MADE_UP))
    }
    known = {category: found for category, found in values.items() if category != "terkini"}
    return {
        "run_id": run.run_id,
        "system": run.data.system_id,
        "setup": run.setup,
        "release": run.release,
        "incomplete": sum(score.score is None for score in run.data.scores),
        "categories": {c: _numbers(bootstrap_mean(found)) for c, found in values.items()},
        "average": _numbers(bootstrap_macro(values)) if len(values) > 1 else None,
        "average_without_terkini": _numbers(bootstrap_macro(known)) if len(known) > 1 else None,
        "companies": parts,
    }


def _ordered(runs: Iterable[SiteRun]) -> list[SiteRun]:
    systems, setups = list(words.SYSTEM_NAMES), list(words.SETUP_NAMES)
    return sorted(runs, key=lambda r: (systems.index(r.data.system_id), setups.index(r.setup)))


def group_data(
    group: Group, runs: Sequence[SiteRun], items: Mapping[str, Item]
) -> dict[str, Any] | None:
    mine = _ordered(run for run in runs if run.group is group)
    if not mine:
        return None
    names = [(run.data.system_id, run.setup) for run in mine]
    if len(set(names)) < len(names):
        raise SiteError(f"two runs of the same model and setup on the {group.name.lower()}")
    companies = company_groups(items.values())
    asked = {score.item_id for run in mine for score in run.data.scores}
    changes = []
    if group.layer:
        try:
            compared = build_comparison([run.data for run in mine], BASELINE, companies)
        except ValueError as exc:
            raise SiteError(f"{group.name}: {exc}") from exc
        for system in compared["systems"]:
            for setup in system["setups"]:
                changes += [
                    {"system": system["system_id"], "setup": setup["setup"]} | row
                    for row in setup["changes"]
                ]
    return {
        "id": group.id,
        "name": group.name,
        "note": group.note,
        "layer": group.layer,
        "questions": {c: sum(items[i].category == c for i in asked) for c in CATEGORIES},
        "runs": [run_row(run, companies) for run in mine],
        "changes": changes,
    }


def findings(changes: Sequence[Mapping[str, Any]], setup: str) -> dict[str, str]:
    """Per category, what the layer did in every model: `better`, `worse` or `not shown`.

    A change counts only when its 95% interval leaves out zero for all models.
    """
    result = {}
    for category in CATEGORIES:
        rows = [r for r in changes if r["name"] == category and r["setup"] == setup]
        if rows:
            better, worse = all(r["low"] > 0 for r in rows), all(r["high"] < 0 for r in rows)
            result[category] = "better" if better else "worse" if worse else "not shown"
    return result


# --- Everything -----------------------------------------------------------------------------


def _answer(index: int, run: SiteRun, score: ItemScore) -> dict[str, Any]:
    generation = run.generations[score.item_id]
    layer = run.manifest.layer is not None and run.setup != BASELINE
    return {
        "run": index,
        "text": generation.output_text or "",
        "score": score.score,
        "problems": score.failure_tags,
        "checks": [[check.name, check.status] for check in score.checks if check.status != "na"],
        "read_by": score.extraction,
        "ended": generation.finish_reason,
        "steps": steps(generation.trace) if layer else None,
    }


def _system(system_id: str, runs: Sequence[SiteRun]) -> dict[str, Any]:
    mine = [run.manifest for run in runs if run.data.system_id == system_id]
    files = {(manifest.model_file, manifest.model_sha256) for manifest in mine}
    if len(files) != 1:
        raise SiteError(f"the runs of {system_id} used {len(files)} different model files")
    file, sha256 = files.pop()
    return {
        "id": system_id,
        "name": words.SYSTEM_NAMES[system_id],
        "set": next(models.id for models in words.MODEL_SETS if system_id in models.systems),
        "upstream": mine[0].system.get("upstream"),
        "file": file,
        "sha256": sha256,
    }


def build_data(
    folders: Iterable[Path], items_dir: Path, heldout_dir: Path, about: Mapping[str, Any]
) -> dict[str, Any]:
    """File name (without `.json`) to content. `about` is added to the summary as it is."""
    runs = _ordered(load_site_run(f, items_dir, heldout_dir) for f in find_runs(folders))
    sets = {"first": load_items(items_dir), "new": load_items(heldout_dir)}
    items = {item.id: item for found in sets.values() for item in found}
    set_of = {item.id: name for name, found in sets.items() for item in found}
    groups = [found for g in GROUPS if (found := group_data(g, runs, items))]
    tags = list(words.PROBLEM_NAMES)

    asked: dict[str, list[list[Any]]] = {}
    details: dict[str, dict[str, Any]] = {}
    for index, run in enumerate(runs):
        for score in run.data.scores:
            item = items[score.item_id]
            problems = [tags.index(tag) for tag in score.failure_tags]
            asked.setdefault(item.id, []).append([index, score.score, problems])
            part = details.setdefault(f"{set_of[item.id]}-{item.category}", {})
            detail = part.setdefault(item.id, question_detail(item) | {"answers": []})
            detail["answers"].append(_answer(index, run, score))
    order = sorted(
        asked, key=lambda i: (set_of[i] != "new", CATEGORIES.index(items[i].category), i)
    )
    # The first new question of each category: a fixed rule, so nobody picked the nicest ones.
    first_new: dict[str, str] = {}
    for item_id in (i for i in order if set_of[i] == "new"):
        first_new.setdefault(items[item_id].category, item_id)
    started = [run.manifest.started_at for run in runs]
    systems = list(dict.fromkeys(run.data.system_id for run in runs))
    summary = {
        **about,
        "from": f"{min(started):%Y-%m-%d}",
        "to": f"{max(started):%Y-%m-%d}",
        "counts": {
            "questions": len(asked),
            "answers": sum(len(found) for found in asked.values()),
            "runs": len(runs),
        },
        "categories": [{"id": c, **vars(words.CATEGORY_NAMES[c])} for c in CATEGORIES],
        "systems": [_system(system, runs) for system in systems],
        "model_sets": [
            {"id": m.id, "name": m.name, "billions": m.billions, "note": m.note}
            for m in words.MODEL_SETS
            if any(system in m.systems for system in systems)
        ],
        "setups": [{"id": s, **vars(name)} for s, name in words.SETUP_NAMES.items()],
        "problems": [{"id": t, **vars(name)} for t, name in words.PROBLEM_NAMES.items()],
        "checks": words.CHECK_NAMES,
        "runs": [
            {"id": r.run_id, "system": r.data.system_id, "setup": r.setup, "group": r.group.id}
            for r in runs
        ],
        "groups": groups,
        "examples": list(first_new.values()),
    }
    index = [
        {
            "id": i,
            "set": set_of[i],
            "category": items[i].category,
            "question": items[i].question,
            "answers": asked[i],
        }
        for i in order
    ]
    return {"summary": summary, "questions": index} | {
        f"answers/{name}": found for name, found in sorted(details.items())
    }
