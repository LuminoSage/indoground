"""The change from one layer setup to the others (SPEC 13, `indoground report --compare base`).

Each run of a system is compared with that system's baseline run on the items both scored: the mean
change per category with a paired bootstrap 95% CI, how many items got better or worse, and the
failure tags before and after. Layer runs only: closed runs judge `terkini` by another rule.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING, Any

from indoground.schema import CATEGORIES, Item
from indoground.stats import Estimate, bootstrap_macro, paired_difference

if TYPE_CHECKING:
    from indoground.report import RunData

REAL, MADE_UP = "real companies", "made-up companies"


def company_groups(items: Iterable[Item]) -> dict[str, str]:
    """`periode` items by the kind of company their documents are about."""
    return {
        item.id: MADE_UP if all(doc.synthetic for doc in item.context_docs) else REAL
        for item in items
        if item.category == "periode" and item.context_docs
    }


def _numbers(estimate: Estimate) -> dict[str, float | int]:
    return {"value": estimate.value, "low": estimate.low, "high": estimate.high, "n": estimate.n}


def _scores(run: RunData) -> dict[str, tuple[str, float]]:
    return {s.item_id: (s.category, s.score) for s in run.scores if s.score is not None}


def _change(name: str, before: list[float], after: list[float]) -> dict[str, Any] | None:
    estimate = paired_difference(after, before)
    if estimate is None:
        return None
    return {
        "name": name,
        "before": sum(before) / len(before),
        "after": sum(after) / len(after),
        "better": sum(b > a for a, b in zip(before, after, strict=True)),
        "worse": sum(b < a for a, b in zip(before, after, strict=True)),
    } | _numbers(estimate)


def _changes(base: RunData, run: RunData, groups: Mapping[str, str]) -> list[dict[str, Any]]:
    before, after = _scores(base), _scores(run)
    shared = sorted(before.keys() & after.keys())
    rows, by_category = [], {}
    for category in CATEGORIES:
        ids = [i for i in shared if before[i][0] == category]
        parts = {category: ids}
        for group in sorted({groups[i] for i in ids if i in groups}, reverse=True):
            parts[f"{category}, {group}"] = [i for i in ids if groups.get(i) == group]
        for name, part in parts.items():
            row = _change(name, [before[i][1] for i in part], [after[i][1] for i in part])
            if row:
                rows.append(row)
        by_category[category] = [after[i][1] - before[i][1] for i in ids]
    overall = bootstrap_macro(by_category)
    if overall:
        means = [r for r in rows if r["name"] in CATEGORIES]
        rows.append(
            {
                "name": "overall (macro)",
                "before": sum(r["before"] for r in means) / len(means),
                "after": sum(r["after"] for r in means) / len(means),
                "better": sum(r["better"] for r in means),
                "worse": sum(r["worse"] for r in means),
            }
            | _numbers(overall)
        )
    return rows


def _tags(runs: list[RunData]) -> list[dict[str, Any]]:
    """Items with each failure tag, per setup."""
    counts = {
        str(run.setup): Counter(
            (s.category, tag) for s in run.scores if s.score is not None for tag in s.failure_tags
        )
        for run in runs
    }
    found = {key for counter in counts.values() for key in counter}
    return [
        {
            "category": category,
            "tag": tag,
            "items": {k: c[category, tag] for k, c in counts.items()},
        }
        for category, tag in sorted(found, key=lambda k: (CATEGORIES.index(k[0]), k[1]))
    ]


def build_comparison(
    runs: list[RunData], baseline: str, groups: Mapping[str, str] | None = None
) -> dict[str, Any]:
    """Raises `ValueError` when a system has no baseline run, or a setup twice."""
    by_system: dict[str, dict[str, RunData]] = {}
    for run in runs:
        if run.setup is None:
            continue
        setups = by_system.setdefault(run.system_id, {})
        if run.setup in setups:
            raise ValueError(f"two runs of {run.system_id} with the setup `{run.setup}`")
        setups[run.setup] = run
    if not by_system:
        raise ValueError("--compare needs layer runs")
    systems = []
    for system_id, setups in by_system.items():
        if baseline not in setups:
            raise ValueError(f"{system_id} has no run with the setup `{baseline}`")
        base = setups.pop(baseline)
        systems.append(
            {
                "system_id": system_id,
                "baseline_run": base.run_id,
                "setups": [
                    {
                        "setup": name,
                        "run_id": run.run_id,
                        "changes": _changes(base, run, groups or {}),
                    }
                    for name, run in setups.items()
                ],
                "failure_tags": _tags([base, *setups.values()]),
            }
        )
    return {"baseline": baseline, "systems": systems}


# --- Markdown -------------------------------------------------------------------------------


def _pct(value: float) -> str:
    return f"{100 * value:.1f}"


def _points(value: float) -> str:
    text = f"{100 * value:+.1f}"
    return "0.0" if text in ("+0.0", "-0.0") else text


def render_comparison(comparison: dict[str, Any]) -> list[str]:
    baseline = comparison["baseline"]
    lines = [
        "",
        f"## Change from `{baseline}`",
        "",
        f"The same questions with and without parts of the layer: each setup minus `{baseline}`, "
        "in percentage points, with a paired bootstrap 95% CI. An interval that includes 0 does "
        "not show a change. Better and worse count the questions whose score went up or down.",
    ]
    for system in comparison["systems"]:
        lines += [
            "",
            f"### {system['system_id']}",
            "",
            f"| Category | Setup | Items | `{baseline}` | With setup | Change | 95% CI | Better "
            "| Worse |",
            "| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |",
        ]
        names = dict.fromkeys(row["name"] for s in system["setups"] for row in s["changes"])
        for name in names:
            for setup in system["setups"]:
                for row in (r for r in setup["changes"] if r["name"] == name):
                    lines.append(
                        f"| {name} | {setup['setup']} | {row['n']} | {_pct(row['before'])}% | "
                        f"{_pct(row['after'])}% | {_points(row['value'])} | "
                        f"[{_points(row['low'])}, {_points(row['high'])}] | {row['better']} | "
                        f"{row['worse']} |"
                    )
        if system["failure_tags"]:
            setups = [baseline, *(s["setup"] for s in system["setups"])]
            lines += [
                "",
                "Failure tags before and after (items with the tag):",
                "",
                "| Category | Tag | " + " | ".join(setups) + " |",
                "| --- | --- |" + " ---: |" * len(setups),
            ]
            for row in system["failure_tags"]:
                counts = " | ".join(str(row["items"][name]) for name in setups)
                lines.append(f"| {row['category']} | `{row['tag']}` | {counts} |")
    return lines
