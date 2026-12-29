"""Labels by a person: drawing the answers, the page, and the agreement (SPEC 9)."""

from __future__ import annotations

import csv
import json
import re
from collections import Counter
from pathlib import Path

import pytest
from typer.testing import CliRunner

from indoground.cli import app
from indoground.io import read_items
from indoground.labels import (
    COLUMNS,
    LabelError,
    choose,
    export,
    gold_text,
    read_labels,
    rows,
    verdict_of,
)
from indoground.paths import ITEMS_DIR
from indoground.report import RunData
from indoground.schema import CATEGORIES, ItemScore
from indoground.stats import bootstrap_kappa

ITEMS = {item.id: item for path in ITEMS_DIR.glob("*.jsonl") for item in read_items(path)}
cli = CliRunner()


def run(name: str, wrong_every: int = 2, answer: str = "") -> RunData:
    scores, outputs = [], {}
    for n, item in enumerate(ITEMS.values()):
        score = 0.0 if n % wrong_every == 0 else 1.0
        scores.append(
            ItemScore(run_id=name, item_id=item.id, category=item.category, score=score, checks=[])
        )
        outputs[item.id] = answer or f"Jawaban {name} {item.id}"
    return RunData(name, name, "closed", scores, outputs)


RUNS = [(f"results/{name}", run(name)) for name in ("satu", "dua", "tiga")]


def test_the_draw_is_even_over_categories_verdicts_and_systems() -> None:
    chosen = choose(RUNS, 50)
    assert len(chosen) == 50 == len({(c.item_id, c.answer) for c in chosen})
    assert Counter(c.category for c in chosen) == dict.fromkeys(CATEGORIES, 10)
    scores = {(r.run_id, s.item_id): s.score for _, r in RUNS for s in r.scores}
    right = Counter(c.category for c in chosen if scores[c.run_id, c.item_id] == 1)
    assert set(right.values()) == {5}
    systems = Counter(c.run_id for c in chosen)
    assert max(systems.values()) - min(systems.values()) <= len(CATEGORIES)
    assert len({c.item_id for c in chosen}) == 50, "an item came twice while others were left"


def test_the_draw_repeats_with_its_seed_and_can_leave_items_out() -> None:
    assert choose(RUNS, 50) == choose(RUNS, 50) != choose(RUNS, 50, seed=1)
    left_out = {c.item_id for c in choose(RUNS, 20)}
    assert not left_out & {c.item_id for c in choose(RUNS, 50, exclude=left_out)}


def test_the_same_answer_of_two_runs_counts_once() -> None:
    twins = [("a", run("a", answer="Sama")), ("b", run("b", answer="Sama"))]
    assert {c.run_id for c in choose(twins, 50)} == {"a"}


def test_too_few_answers_is_an_error() -> None:
    with pytest.raises(LabelError, match="only"):
        choose(RUNS[:1], 400)


def test_nothing_shown_gives_the_verdict_away(tmp_path: Path) -> None:
    chosen = choose(RUNS, 50)
    page = tmp_path / "page.html"
    export(chosen, ITEMS, tmp_path / "labels", page, seed=0)
    table = rows(chosen, ITEMS)
    assert all(set(row) == set(COLUMNS) and row["verdict"] == "" for row in table)
    shown = re.search(r"const data = (.*);", page.read_text("utf-8"))
    assert shown is not None
    assert json.loads(shown[1])["rows"] == table
    key = json.loads((tmp_path / "labels" / "key.json").read_text())
    assert set(key["rows"][0]) == {"nr", "run", "item_id"}
    with pytest.raises(LabelError, match="never overwritten"):
        export(chosen, ITEMS, tmp_path / "labels", page, seed=0)


def test_an_answer_cannot_break_out_of_the_page(tmp_path: Path) -> None:
    bad = "</script><script>alert(1)</script><!-- "
    export(choose([("a", run("a", answer=bad))], 5), ITEMS, tmp_path / "x", tmp_path / "p.html", 0)
    page = (tmp_path / "p.html").read_text("utf-8")
    assert page.count("<script>") == 1 and page.count("</script>") == 1 and "<!--" not in page


def test_every_ready_item_has_a_gold_text() -> None:
    for item in ITEMS.values():
        text = gold_text(item, layer=True)
        assert text and "None" not in text, item.id
    assert "right when it names" in gold_text(ITEMS["terkini-0001"], layer=False)
    assert "Declining: wrong" in gold_text(ITEMS["terkini-0001"], layer=True)


def test_kappa_matches_a_worked_example() -> None:
    # 20 yes/yes, 5 yes/no, 10 no/yes, 15 no/no: agreement 0.70, by chance 0.50, kappa 0.40.
    first = ["yes"] * 25 + ["no"] * 25
    second = ["yes"] * 20 + ["no"] * 5 + ["yes"] * 10 + ["no"] * 15
    found = bootstrap_kappa(first, second)
    assert found is not None and found.value == pytest.approx(0.4)
    assert found.low < 0.4 < found.high and found.n == 50
    perfect = bootstrap_kappa(first, first)
    assert perfect is not None and (perfect.value, perfect.low, perfect.high) == (1, 1, 1)
    assert bootstrap_kappa(["yes"] * 5, ["yes"] * 5) is None
    assert bootstrap_kappa([], []) is None
    with pytest.raises(ValueError, match="same length"):
        bootstrap_kappa(["yes"], [])


def test_verdicts_follow_the_scores() -> None:
    assert [verdict_of(s) for s in (1.0, 0.5, 0.0)] == ["right", "partly", "wrong"]


# --- The commands ---------------------------------------------------------------------------


def write_run(folder: Path, wrong_every: int) -> None:
    folder.mkdir(parents=True)
    data = run(folder.name, wrong_every)
    manifest = {
        "run_id": folder.name,
        "system": {"system_id": folder.name},
        "mode": "closed",
        "items_file_hashes": {},
        "temperature": 0.0,
        "max_tokens": 1024,
        "context_tokens": 8192,
        "counts": {"selected": 1, "new": 1, "cached": 0, "resumed": 0, "errors": 0},
        "started_at": "2026-12-29T00:00:00Z",
    }
    (folder / "manifest.json").write_text(json.dumps(manifest), "utf-8")
    lines = "".join(s.model_dump_json() + "\n" for s in data.scores)
    (folder / "scores.jsonl").write_text(lines, "utf-8")
    generations = [
        {
            "run_id": folder.name,
            "system_id": folder.name,
            "mode": "closed",
            "item_id": item_id,
            "prompt_hash": "h",
            "messages": [],
            "output_text": text,
            "created_at": "2026-12-29T00:00:00Z",
        }
        for item_id, text in data.outputs.items()
    ]
    text = "".join(json.dumps(g) + "\n" for g in generations)
    (folder / "generations.jsonl").write_text(text, "utf-8")


def fill(path: Path, verdict_for: dict[str, str], delimiter: str = ",") -> None:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        written_with = ";" if handle.readline().startswith("nr;") else ","
        handle.seek(0)
        table = list(csv.DictReader(handle, delimiter=written_with))
    for row in table:
        row["verdict"] = verdict_for.get(row["nr"], "")
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, COLUMNS, delimiter=delimiter)
        writer.writeheader()
        writer.writerows(table)


@pytest.mark.parametrize("delimiter", [",", ";"])  # Excel writes ";" in some countries
def test_export_label_and_agree(tmp_path: Path, delimiter: str) -> None:
    for name, wrong_every in (("satu", 2), ("dua", 3)):
        write_run(tmp_path / "runs" / name, wrong_every)
    out, page = tmp_path / "labels", tmp_path / "page.html"
    folders = [str(tmp_path / "runs" / name) for name in ("satu", "dua")]
    made = cli.invoke(app, ["label", "export", *folders, "--out", str(out), "--page", str(page)])
    assert made.exit_code == 0 and "50 answers" in made.output, made.output

    labels, key = out / "labels.csv", json.loads((out / "key.json").read_text())
    scores = {}
    for folder in folders:
        for line in Path(folder, "scores.jsonl").read_text("utf-8").splitlines():
            row = json.loads(line)
            scores[Path(folder).name, row["item_id"]] = verdict_of(row["score"])
    truth = {str(r["nr"]): scores[Path(r["run"]).name, r["item_id"]] for r in key["rows"]}
    flipped = next(nr for nr, verdict in truth.items() if verdict == "wrong")
    fill(labels, truth | {flipped: "partly", "50": "unsure", "49": ""}, delimiter)
    result = cli.invoke(app, ["label", "agree", "--labels", str(labels)])
    assert result.exit_code == 0, result.output
    text = (out / "agreement.md").read_text("utf-8")
    assert "48 answers labelled, 47 with the same verdict" in text
    assert "Left out as unsure: 50." in text and "Not labelled yet: 1." in text
    item = next(r["item_id"] for r in key["rows"] if str(r["nr"]) == flipped)
    assert f"| {flipped} | {item} | partly | wrong |" in text

    fill(labels, truth, delimiter)
    result = cli.invoke(app, ["label", "agree", "--labels", str(labels)])
    assert "kappa, 95% CI: 1.00 [1.00, 1.00]" in result.output


def test_an_unknown_verdict_is_an_error(tmp_path: Path) -> None:
    path = tmp_path / "labels.csv"
    path.write_text("nr,verdict,note\n1,benar,\n", "utf-8")
    with pytest.raises(LabelError, match="row 1"):
        read_labels(path)
