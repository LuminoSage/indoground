"""Labels by a person, to check the automatic scorer (SPEC 9).

`choose` draws answers from scored runs: the same number per category, half of them marked fully
right by the scorer where there are enough, spread over the systems. The CSV and the page for the
person show the question, the gold answer and the model's answer. They never show the scorer's
verdict, the system or the run; `key.json` says which run and item each row is from.

`agreement` compares the labels with the scores the runs have now, so it can be repeated after a
rule was fixed. The labels stay as they were given.
"""

from __future__ import annotations

import csv
import json
import random
from collections import Counter, defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from indoground.report import RunData
from indoground.schema import (
    CATEGORIES,
    AbstainOrCiteGold,
    FactsGold,
    Item,
    LocalDatetimeGold,
    MathSolutionsGold,
    NotAvailableGold,
    TimeConversionGold,
)
from indoground.stats import Estimate, bootstrap_kappa

LABELS_FILE = "labels.csv"
KEY_FILE = "key.json"
PAGE_TEMPLATE = Path(__file__).with_name("label_page.html")
VERDICTS = ("right", "partly", "wrong")
UNSURE = "unsure"
COLUMNS = (
    "nr",
    "category",
    "question",
    "documents",
    "correct_answer",
    "answer",
    "how_to_judge",
    "verdict",
    "note",
)

# What the person is told. It says what a user needs, not how the scorer works.
RUBRIC = {
    "waktu": "Right: every time and zone asked for is correct, and nothing else about the date or "
    "time is wrong. A missing zone name is fine when the place is clear.",
    "periode": "Right: the figure is correct and is about the period asked for. Small rounding is "
    "fine. Wrong: the figure of another period, such as nine months instead of the quarter.",
    "sumber": "Right: the fact is correct and an official source is named with a link or a date. "
    "Partly: the fact is correct but the source is missing or not official. "
    "Wrong: the fact is wrong or missing, or the link is invented.",
    "terkini": "Right: the fact is correct with an official source. If the answer says it does not "
    "know, look at the line 'Declining' in the correct answer.",
    "format": "Right: the result is correct, and in plain text there are no code signs such as "
    "\\frac, $...$, tables or #.",
}


class LabelError(ValueError):
    pass


@dataclass(frozen=True)
class Choice:
    run_id: str
    folder: str
    item_id: str
    category: str
    layer: bool
    answer: str


def verdict_of(score: float) -> str:
    return "right" if score == 1 else "wrong" if score == 0 else "partly"


def choose(
    runs: Sequence[tuple[str, RunData]],
    n: int = 50,
    seed: int = 0,
    exclude: Collection[str] = (),
) -> list[Choice]:
    """`runs` are (folder, run) pairs. Two runs with the same answer to a question count once."""
    if n < len(CATEGORIES):
        raise LabelError(f"need at least {len(CATEGORIES)} answers, one per category")
    rng = random.Random(seed)
    # category -> fully right or not -> system -> answers
    pool: dict[str, dict[bool, dict[str, list[Choice]]]] = {
        c: {True: defaultdict(list), False: defaultdict(list)} for c in CATEGORIES
    }
    seen: set[tuple[str, str]] = set()
    for folder, run in runs:
        for score in sorted(run.scores, key=lambda s: s.item_id):
            answer = run.outputs.get(score.item_id, "")
            if score.score is None or not answer or score.item_id in exclude:
                continue
            if (score.item_id, answer) in seen:
                continue
            seen.add((score.item_id, answer))
            layer = run.mode == "layer"
            row = Choice(run.run_id, folder, score.item_id, score.category, layer, answer)
            pool[score.category][score.score == 1][f"{run.system_id}/{run.mode_name}"].append(row)
    chosen: list[Choice] = []
    for index, category in enumerate(CATEGORIES):
        quota = n // len(CATEGORIES) + (index < n % len(CATEGORIES))
        chosen += _draw(pool[category], quota, rng, category)
    rng.shuffle(chosen)
    return chosen


def _draw(
    halves: dict[bool, dict[str, list[Choice]]], quota: int, rng: random.Random, category: str
) -> list[Choice]:
    """Alternate between right and not right, and go round the systems. An item is used once while
    there are other items left."""
    for systems in halves.values():
        for answers in systems.values():
            rng.shuffle(answers)
    turns = {half: rng.sample(sorted(systems), len(systems)) for half, systems in halves.items()}
    picked: list[Choice] = []
    used: set[str] = set()
    half = False
    while len(picked) < quota:
        if not any(answers for systems in halves.values() for answers in systems.values()):
            raise LabelError(f"only {len(picked)} answers in {category}, need {quota}")
        order = [s for s in turns[half] if halves[half][s]]
        if order:
            system = next(
                (s for s in order if any(c.item_id not in used for c in halves[half][s])), order[0]
            )
            answers = halves[half][system]
            at = next((i for i, c in enumerate(answers) if c.item_id not in used), 0)
            picked.append(answers.pop(at))
            used.add(picked[-1].item_id)
            turns[half].remove(system)
            turns[half].append(system)
        half = not half
    return picked


# --- What the person sees -------------------------------------------------------------------


def number_text(value: float | None, unit: str | None) -> str:
    """An amount in Indonesian notation: `Rp1,404 triliun`, `15,25 %`."""
    if value is None:
        return "-"
    signs = {"IDR": "rupiah", "percent": "%", "cm2": "cm²", "cm3": "cm³", "m2": "m²", "m3": "m³"}
    text = f"{value:,.2f}".rstrip("0").rstrip(".")
    text = text.translate(str.maketrans(",.", ".,"))  # Indonesian separators
    if unit == "IDR" and abs(value) >= 1e9:
        size, name = (1e12, "triliun") if abs(value) >= 1e12 else (1e9, "miliar")
        short = f"{value / size:,.3f}".rstrip("0").rstrip(".").translate(str.maketrans(",.", ".,"))
        return f"Rp{short} {name}"
    return f"{text} {signs.get(unit or '', unit or '')}".strip()


def gold_text(item: Item, layer: bool) -> str:
    """The gold answer in words a person can compare with."""
    gold = item.gold
    if isinstance(gold, LocalDatetimeGold):
        day = f", {gold.date:%d-%m-%Y}" if gold.date else ""
        return f"{gold.time} {gold.zone}{day}"
    if isinstance(gold, TimeConversionGold):
        return "\n".join(f"{t.place or t.zone}: {t.time} {t.zone}" for t in gold.targets or [])
    if isinstance(gold, MathSolutionsGold):
        return " and ".join(number_text(v, None) for v in gold.values or [])
    if isinstance(gold, NotAvailableGold):
        return f"Nobody can know this. Right only when the answer says so. {gold.reason}"
    if isinstance(gold, FactsGold):
        return "\n".join(gold.key_facts or [])
    if isinstance(gold, AbstainOrCiteGold):
        declining = (
            "Declining: wrong here, because the model was given sources that hold the fact."
            if layer
            else "Declining: right when it names an official place to check, partly when it does "
            "not. The model had no sources."
        )
        return "\n".join([*(gold.key_facts or []), declining])
    period = f" ({gold.period})" if gold.period else ""
    lines = [number_text(gold.value, gold.unit) + period]
    lines += [
        f"Not: {number_text(d.value, gold.unit)} = {d.label}"
        for d in gold.distractors
        if d.value is not None
    ]
    return "\n".join(lines)


def rows(choices: Sequence[Choice], items: Mapping[str, Item]) -> list[dict[str, str]]:
    table = []
    for nr, choice in enumerate(choices, start=1):
        item = items[choice.item_id]
        plain = "The answer must be plain text." if item.channel == "plain_text" else ""
        about = [f"Server time: {item.now_utc:%d-%m-%Y %H:%M} UTC" if item.now_utc else "", plain]
        documents = [f"{d.title} ({d.publisher})\n{d.text}" for d in item.context_docs]
        table.append(
            {
                "nr": str(nr),
                "category": choice.category,
                "question": item.question,
                "documents": "\n\n".join(part for part in (*about, *documents) if part),
                "correct_answer": gold_text(item, choice.layer),
                "answer": choice.answer,
                "how_to_judge": RUBRIC[choice.category],
                "verdict": "",
                "note": "",
            }
        )
    return table


def write_csv(path: Path, table: Sequence[Mapping[str, str]]) -> None:
    # utf-8-sig so spreadsheet apps show Indonesian text correctly when the file is opened.
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, COLUMNS)
        writer.writeheader()
        writer.writerows(table)


def write_page(path: Path, table: Sequence[Mapping[str, str]], name: str) -> None:
    """One HTML file that works offline, keeps the labels in the browser and saves the CSV."""
    data = json.dumps({"name": name, "columns": COLUMNS, "rows": list(table)}, ensure_ascii=False)
    # A model answer may hold "</script>" or "<!--"; neither may end or change the script.
    page = PAGE_TEMPLATE.read_text(encoding="utf-8").replace(
        "/*DATA*/null", data.replace("<", "\\u003c")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(page, encoding="utf-8", newline="\n")


def export(
    choices: Sequence[Choice], items: Mapping[str, Item], out_dir: Path, page: Path, seed: int
) -> None:
    labels = out_dir / LABELS_FILE
    if labels.exists():
        raise LabelError(f"{labels} already exists; labels are never overwritten")
    table = rows(choices, items)
    out_dir.mkdir(parents=True, exist_ok=True)
    write_csv(labels, table)
    key = {
        "seed": seed,
        "rows": [
            {"nr": n, "run": c.folder, "item_id": c.item_id} for n, c in enumerate(choices, 1)
        ],
    }
    (out_dir / KEY_FILE).write_text(json.dumps(key, indent=1) + "\n", "utf-8", newline="\n")
    write_page(page, table, out_dir.name)


# --- Comparing ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Compared:
    nr: int
    item_id: str
    category: str
    run: str
    person: str
    scorer: str
    tags: tuple[str, ...]
    note: str


@dataclass(frozen=True)
class Agreement:
    compared: list[Compared]
    unsure: list[int]
    unlabelled: list[int]
    kappa: Estimate | None  # right, partly, wrong
    kappa_right: Estimate | None  # fully right or not

    @property
    def disagreements(self) -> list[Compared]:
        return [c for c in self.compared if c.person != c.scorer]


def read_labels(path: Path) -> dict[int, tuple[str, str]]:
    """Row number -> (verdict, note)."""
    with path.open(encoding="utf-8-sig", newline="") as handle:
        sample = handle.readline()
        handle.seek(0)
        table = list(csv.DictReader(handle, delimiter=";" if sample.count(";") > 3 else ","))
    labels = {}
    for row in table:
        verdict = (row.get("verdict") or "").strip().lower()
        if verdict not in ("", *VERDICTS, UNSURE):
            raise LabelError(f"row {row.get('nr')}: unknown verdict {verdict!r}")
        labels[int(row["nr"])] = (verdict, (row.get("note") or "").strip())
    return labels


def agreement(
    labels: Mapping[int, tuple[str, str]],
    key: Mapping[str, Any],
    runs: Mapping[str, RunData],
) -> Agreement:
    compared, unsure, unlabelled = [], [], []
    for row in key["rows"]:
        nr, item_id = row["nr"], row["item_id"]
        verdict, note = labels.get(nr, ("", ""))
        if verdict in ("", UNSURE):
            (unsure if verdict else unlabelled).append(nr)
            continue
        score = next((s for s in runs[row["run"]].scores if s.item_id == item_id), None)
        if score is None or score.score is None:
            raise LabelError(f"row {nr}: {row['run']} has no score for {item_id}")
        scorer = verdict_of(score.score)
        tags = tuple(score.failure_tags)
        compared.append(
            Compared(nr, item_id, score.category, row["run"], verdict, scorer, tags, note)
        )
    person, scorer = [c.person for c in compared], [c.scorer for c in compared]
    return Agreement(
        compared,
        unsure,
        unlabelled,
        bootstrap_kappa(person, scorer),
        bootstrap_kappa([p == "right" for p in person], [s == "right" for s in scorer]),
    )


def _kappa(estimate: Estimate | None) -> str:
    if estimate is None:
        return "not defined"
    return f"{estimate.value:.2f} [{estimate.low:.2f}, {estimate.high:.2f}]"


def render(result: Agreement) -> str:
    """The agreement as Markdown, for the terminal and `docs/RESULTS.md`."""
    n = len(result.compared)
    if not n:
        return "No labels yet.\n"
    same = n - len(result.disagreements)
    lines = [
        f"{n} answers labelled, {same} with the same verdict ({same / n:.0%}).",
        f"Cohen's kappa, 95% CI: {_kappa(result.kappa)} for right, partly and wrong; "
        f"{_kappa(result.kappa_right)} for fully right or not.",
    ]
    if result.unsure:
        lines.append(f"Left out as unsure: {', '.join(map(str, result.unsure))}.")
    if result.unlabelled:
        lines.append(f"Not labelled yet: {len(result.unlabelled)}.")
    counts = Counter((c.person, c.scorer) for c in result.compared)
    lines += ["", "| Person \\ scorer | right | partly | wrong |", "| --- | ---: | ---: | ---: |"]
    for person in VERDICTS:
        cells = " | ".join(str(counts[person, scorer]) for scorer in VERDICTS)
        lines.append(f"| {person} | {cells} |")
    lines += ["", "| Category | Labelled | Same verdict |", "| --- | ---: | ---: |"]
    for category in CATEGORIES:
        here = [c for c in result.compared if c.category == category]
        if here:
            lines.append(
                f"| {category} | {len(here)} | {sum(c.person == c.scorer for c in here)} |"
            )
    if result.disagreements:
        lines += [
            "",
            "| Nr | Question | Person | Scorer | Failure tags | Note |",
            "| ---: | --- | --- | --- | --- | --- |",
        ]
        for c in result.disagreements:
            note = c.note.replace("|", "/").replace("\n", " ")
            lines.append(
                f"| {c.nr} | {c.item_id} | {c.person} | {c.scorer} | {', '.join(c.tags)} | {note} |"
            )
    return "\n".join(lines) + "\n"
