"""`indoground report` (SPEC 13): `summary.json`, `report.md` and `items.csv` for one or more runs.

Accuracy is the mean item score per category with a 95% bootstrap CI; overall is the macro
average over the categories a run covers. Incomplete items (score None) are counted, listed by
reason and left out of every accuracy figure. Paired differences compare two runs on the items
both scored. `--compare` replaces them with the change from one layer setup to the others.
"""

from __future__ import annotations

import csv
import datetime as dt
import itertools
import json
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from indoground.compare import build_comparison, render_comparison
from indoground.runstore import GENERATIONS_FILE, MANIFEST_FILE, SCORES_FILE, read_generations
from indoground.schema import CATEGORIES, ItemScore, RunManifest
from indoground.scoring import read_scores
from indoground.stats import Estimate, bootstrap_macro, bootstrap_mean, paired_difference


class ReportError(ValueError):
    pass


@dataclass
class RunData:
    run_id: str
    system_id: str
    mode: str
    scores: list[ItemScore]
    outputs: dict[str, str]
    setup: str | None = None  # the layer config's name, in layer mode

    @property
    def mode_name(self) -> str:
        """The mode as run ids show it: `closed`, `layer-full`."""
        return f"{self.mode}-{self.setup}" if self.setup else self.mode


def load_run(runs_dir: Path, run_id: str) -> RunData:
    run_dir = runs_dir / run_id
    scores_path = run_dir / SCORES_FILE
    if not scores_path.is_file():
        raise ReportError(f"{run_id} has no {SCORES_FILE}; run `indoground score --run {run_id}`")
    manifest = RunManifest.model_validate_json((run_dir / MANIFEST_FILE).read_text("utf-8"))
    outputs = {g.item_id: g.output_text or "" for g in read_generations(run_dir / GENERATIONS_FILE)}
    return RunData(
        run_id=run_id,
        system_id=str(manifest.system["system_id"]),
        mode=manifest.mode,
        scores=read_scores(scores_path),
        outputs=outputs,
        setup=manifest.layer["config"]["name"] if manifest.layer else None,
    )


def _estimate(estimate: Estimate | None) -> dict[str, float | int] | None:
    if estimate is None:
        return None
    return {"value": estimate.value, "low": estimate.low, "high": estimate.high, "n": estimate.n}


def _scored(run: RunData, category: str) -> dict[str, float]:
    return {
        s.item_id: s.score for s in run.scores if s.category == category and s.score is not None
    }


def _same_rule(a: RunData, b: RunData, category: str) -> bool:
    """Closed runs earn `terkini` points for declining, layer runs for a sourced answer."""
    return category != "terkini" or (a.mode == "layer") == (b.mode == "layer")


def build_summary(
    runs: list[RunData],
    today: dt.date | None = None,
    compare: str | None = None,
    groups: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """`compare` names the layer setup to measure the others against; `groups` splits items of a
    category in that comparison (item id to group name)."""
    summary_runs = []
    for run in runs:
        categories: dict[str, Any] = {}
        by_category: dict[str, list[float]] = {}
        for category in CATEGORIES:
            in_category = [s for s in run.scores if s.category == category]
            values = list(_scored(run, category).values())
            by_category[category] = values
            tags = Counter(t for s in in_category if s.score is not None for t in s.failure_tags)
            categories[category] = {
                "items": len(in_category),
                "scored": len(values),
                "incomplete": sum(1 for s in in_category if s.score is None),
                "accuracy": _estimate(bootstrap_mean(values)),
                "failure_tags": dict(sorted(tags.items(), key=lambda kv: (-kv[1], kv[0]))),
            }
        reasons = Counter(
            reason.split(":")[0] for s in run.scores if s.score is None for reason in s.incomplete
        )
        summary_runs.append(
            {
                "run_id": run.run_id,
                "system_id": run.system_id,
                "mode": run.mode_name,
                "items": len(run.scores),
                "scored": sum(1 for s in run.scores if s.score is not None),
                "incomplete": sum(1 for s in run.scores if s.score is None),
                "incomplete_reasons": dict(reasons),
                "overall": _estimate(bootstrap_macro(by_category)),
                "categories": categories,
            }
        )
    paired = []
    for a, b in itertools.combinations(runs, 2):
        for category in (c for c in CATEGORIES if _same_rule(a, b, c)):
            left, right = _scored(a, category), _scored(b, category)
            shared = sorted(set(left) & set(right))
            estimate = paired_difference([left[i] for i in shared], [right[i] for i in shared])
            if estimate is not None:
                paired.append(
                    {"category": category, "a": a.run_id, "b": b.run_id} | _estimate(estimate)
                )
    summary = {
        "generated_on": (today or dt.date.today()).isoformat(),
        "runs": summary_runs,
        "paired": paired,
    }
    if compare is not None:
        summary["comparison"] = build_comparison(runs, compare, groups)
    return summary


def _pct(value: float) -> str:
    return f"{100 * value:.1f}"


def _accuracy_cell(estimate: dict[str, Any] | None) -> tuple[str, str]:
    if estimate is None:
        return "-", "-"
    return f"{_pct(estimate['value'])}%", f"[{_pct(estimate['low'])}, {_pct(estimate['high'])}]"


def render_markdown(summary: dict[str, Any]) -> str:
    runs = summary["runs"]
    labels = {r["run_id"]: f"{r['system_id']} / {r['mode']}" for r in runs}
    lines = [
        "# IndoGround report",
        "",
        f"Generated on {summary['generated_on']} from {len(runs)} run(s). Accuracy is the mean "
        "item score (0, 0.5 or 1) with a 95% bootstrap confidence interval over items "
        "(10,000 resamples, seed 0). Incomplete items are left out of every figure.",
        "",
        "## Runs",
        "",
        "| Run | System | Mode | Items | Scored | Incomplete | Overall (macro) | 95% CI |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for run in runs:
        value, interval = _accuracy_cell(run["overall"])
        lines.append(
            f"| `{run['run_id']}` | {run['system_id']} | {run['mode']} | {run['items']} | "
            f"{run['scored']} | {run['incomplete']} | {value} | {interval} |"
        )
    modes = {r["mode"].split("-")[0] for r in runs}
    if "layer" in modes:
        lines += [
            "",
            "In layer runs a `terkini` answer must be correct and cite an official source. In "
            "closed runs, declining and naming a place to check is right. The two scores are not "
            "comparable, and neither are the overall figures that include them.",
        ]
    comparison = summary.get("comparison")
    if comparison:
        lines += render_comparison(comparison)
    for category in CATEGORIES:
        lines += ["", f"## {category}", ""]
        lines += [
            "| System | Mode | Scored | Incomplete | Accuracy | 95% CI |",
            "| --- | --- | ---: | ---: | ---: | --- |",
        ]
        rows = [r for r in runs if r["categories"][category]["items"]]
        for run in rows:
            stats = run["categories"][category]
            value, interval = _accuracy_cell(stats["accuracy"])
            lines.append(
                f"| {run['system_id']} | {run['mode']} | {stats['scored']} | "
                f"{stats['incomplete']} | {value} | {interval} |"
            )
        if not rows:
            lines.append("| - | - | 0 | 0 | - | - |")
            lines += ["", "No items in this category in these runs."]
            continue
        tags = sorted({t for r in rows for t in r["categories"][category]["failure_tags"]})
        if tags and not comparison:  # the comparison lists them per system
            lines += ["", "Failure tags (items with the tag):", ""]
            lines.append("| Tag | " + " | ".join(labels[r["run_id"]] for r in rows) + " |")
            lines.append("| --- |" + " ---: |" * len(rows))
            for tag in tags:
                counts = [str(r["categories"][category]["failure_tags"].get(tag, 0)) for r in rows]
                lines.append(f"| `{tag}` | " + " | ".join(counts) + " |")
    if not comparison:
        lines += _paired_lines(summary["paired"], labels)
    incomplete = [r for r in runs if r["incomplete"]]
    if incomplete:
        lines += ["", "## Incomplete items", ""]
        for run in incomplete:
            reasons = ", ".join(f"{k} {v}" for k, v in sorted(run["incomplete_reasons"].items()))
            lines.append(f"- {labels[run['run_id']]}: {run['incomplete']} items ({reasons})")
    return "\n".join(lines) + "\n"


def _paired_lines(paired: list[dict[str, Any]], labels: Mapping[str, str]) -> list[str]:
    lines = ["", "## Paired differences", ""]
    if paired:
        lines += [
            "Run A minus run B on the items both scored, in percentage points, with a paired "
            "bootstrap 95% CI.",
            "",
            "| Category | A | B | Shared items | A - B | 95% CI |",
            "| --- | --- | --- | ---: | ---: | --- |",
        ]
        for pair in paired:
            lines.append(
                f"| {pair['category']} | {labels[pair['a']]} | {labels[pair['b']]} | {pair['n']} | "
                f"{_pct(pair['value'])} | [{_pct(pair['low'])}, {_pct(pair['high'])}] |"
            )
    else:
        lines.append("Needs two or more runs that scored the same items.")
    return lines


def write_items_csv(path: Path, runs: list[RunData]) -> None:
    # utf-8-sig so spreadsheet apps show Indonesian text correctly when the file is opened.
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "run_id",
                "system_id",
                "mode",
                "item_id",
                "category",
                "score",
                "failure_tags",
                "incomplete",
                "checks",
                "output_text",
            ]
        )
        for run in runs:
            for s in sorted(run.scores, key=lambda s: s.item_id):
                writer.writerow(
                    [
                        run.run_id,
                        run.system_id,
                        run.mode_name,
                        s.item_id,
                        s.category,
                        "" if s.score is None else s.score,
                        ";".join(s.failure_tags),
                        " | ".join(s.incomplete),
                        ";".join(f"{c.name}={c.status}" for c in s.checks),
                        run.outputs.get(s.item_id, ""),
                    ]
                )


def write_report(
    runs: list[RunData],
    out_dir: Path,
    today: dt.date | None = None,
    compare: str | None = None,
    groups: Mapping[str, str] | None = None,
) -> list[Path]:
    if not runs:
        raise ReportError("no runs given")
    summary = build_summary(runs, today, compare, groups)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = [out_dir / "summary.json", out_dir / "report.md", out_dir / "items.csv"]
    paths[0].write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", "utf-8")
    paths[1].write_text(render_markdown(summary), encoding="utf-8", newline="\n")
    write_items_csv(paths[2], runs)
    return paths
