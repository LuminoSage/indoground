"""The results site (SPEC 13): right numbers, only fair comparisons, nothing that can run."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, get_args

import pytest
import yaml
from typer.testing import CliRunner

from indoground.checks.registry import CHECK_NAMES
from indoground.cli import app
from indoground.corpus.build import CHUNKS_FILE, read_chunks
from indoground.extract import EXTRACTOR_MODEL
from indoground.judge import JUDGE_MODEL
from indoground.layer.router import Intent
from indoground.paths import (
    CONFIGS_DIR,
    CORPUS_DIR,
    HELDOUT_DIR,
    ITEMS_DIR,
    REPO_ROOT,
    RESULTS_DIR,
)
from indoground.publish import phrases, without_passages
from indoground.runner import load_items
from indoground.site import words
from indoground.site.build import MARKER, TEMPLATES, Built, build_site, load_publish_config
from indoground.site.data import GROUPS, SiteError, find_runs, findings, right_answer
from indoground.site.trace import steps

runner = CliRunner()
SPEC = (REPO_ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8")
RESULTS = (REPO_ROOT / "docs" / "RESULTS.md").read_text(encoding="utf-8")
README = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
BASELINE_RUN = "v0.1-baseline"


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> Built:
    return build_site([RESULTS_DIR], tmp_path_factory.mktemp("built") / "site")


def read(built: Built, name: str) -> Any:
    return json.loads((built.folder / "data" / f"{name}.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def summary(built: Built) -> dict[str, Any]:
    return read(built, "summary")


@pytest.fixture(scope="module")
def details(built: Built) -> dict[str, Any]:
    files = (built.folder / "data" / "answers").glob("*.json")
    return {k: v for f in files for k, v in json.loads(f.read_text(encoding="utf-8")).items()}


def group(summary: dict[str, Any], name: str) -> dict[str, Any]:
    return next(found for found in summary["groups"] if found["id"] == name)


# --- The numbers ----------------------------------------------------------------------------


def percent(value: float) -> str:
    return f"{value * 100:.1f}%"


def published_table(section: str, last_row: str) -> dict[str, list[str]]:
    """Model name to its cells, from the table in this part of docs/RESULTS.md that ends so."""
    lines = RESULTS[RESULTS.index(f"## {section}\n") :].splitlines()
    end = next(n for n, line in enumerate(lines) if line.startswith(f"| {last_row} |"))
    start = next(n for n in range(end, 0, -1) if not lines[n].startswith("|")) + 1
    rows = [[c.strip() for c in line.strip("|").split("|")] for line in lines[start : end + 1]]
    return {column[0]: list(column[2:]) for column in zip(*rows, strict=True)}


@pytest.mark.parametrize(
    ("section", "last_row", "set_id", "group_id", "setups"),
    [
        ("New questions", "Average of the four", "9b", "new", ("base", "full", "full_v2")),
        ("GoTo's 27B model", "Average of the four", "27b", "new", ("base", "full_v2")),
        ("GoTo's 27B model", "Average of the five", "27b", "first", ("base", "full_v2")),
    ],
)
def test_scores_are_the_published_ones(
    summary: dict[str, Any],
    section: str,
    last_row: str,
    set_id: str,
    group_id: str,
    setups: tuple[str, ...],
) -> None:
    """Each cell of these tables in docs/RESULTS.md: no layer → (layer 0.1 →) layer 0.2."""
    shown = published_table(section, last_row)
    systems = next(models.systems for models in words.MODEL_SETS if models.id == set_id)
    found = group(summary, group_id)
    names = [c for c in words.CATEGORY_NAMES if found["questions"][c]]
    assert shown["Category"] == [*names, last_row]
    asked = [found["questions"][name] for name in names]
    assert shown["Questions"] == [str(count) for count in [*asked, sum(asked)]]
    assert set(shown) == {"Category", "Questions", *systems.values()}
    for system, title in systems.items():
        mine = {run["setup"]: run for run in found["runs"] if run["system"] == system}
        for index, name in enumerate([*names, None]):
            runs = [mine[setup] for setup in setups]
            values = [r["categories"][name] if name else r["average"] for r in runs]
            assert " → ".join(percent(v["value"]) for v in values) == shown[title][index]


def test_the_two_27b_models_are_level(summary: dict[str, Any], details: dict[str, Any]) -> None:
    """The counts in docs/RESULTS.md and the README, which a table of percentages does not show."""
    right: dict[tuple[str, str, str], set[str]] = {}
    for item_id, detail in details.items():
        for answer in detail["answers"]:
            run = summary["runs"][answer["run"]]
            if answer["score"] == 1:
                key = run["group"], run["setup"], run["system"]
                right.setdefault(key, set()).add(item_id)
    goto, gemma = next(m.systems for m in words.MODEL_SETS if m.id == "27b")
    after, before = right["new", "full_v2", goto], right["new", "base", goto]
    text, readme = " ".join(RESULTS.split()), " ".join(README.split())
    assert len(after) == len(right["new", "full_v2", gemma])
    both = len(after & right["new", "full_v2", gemma])
    assert f"each has {len(after)} of 70 answers right, and {both} of those are the same" in text
    alone = len(before), len(right["new", "base", gemma])
    assert f"GoTo's model has {alone[0]} right and Gemma 3 has {alone[1]}." in text
    assert (
        f"each answers {len(after)} of 70 questions right, from {alone[0]} and {alone[1]}" in readme
    )
    first = [len(right["first", "full_v2", system]) for system in (goto, gemma)]
    assert f"GoTo's model has {first[0]} right and Gemma 3 has {first[1]}. No layer" in text


def test_every_answer_is_on_the_site_once(
    built: Built, summary: dict[str, Any], details: dict[str, Any]
) -> None:
    published = {
        (path.parent.name, row["item_id"])
        for path in RESULTS_DIR.rglob("scores.jsonl")
        for row in map(json.loads, path.read_text(encoding="utf-8").splitlines())
    }
    shown = [(summary["runs"][a["run"]]["id"], i) for i, d in details.items() for a in d["answers"]]
    assert len(shown) == len(set(shown)) == built.counts["answers"]
    assert set(shown) == published
    index = read(built, "questions")
    assert {q["id"]: len(q["answers"]) for q in index} == {
        i: len(d["answers"]) for i, d in details.items()
    }
    for question in index:
        full = details[question["id"]]["answers"]
        for (run, score, tags), answer in zip(question["answers"], full, strict=True):
            assert (run, score) == (answer["run"], answer["score"])
            assert [summary["problems"][tag]["id"] for tag in tags] == answer["problems"]


def test_the_layer_did_not_help_everywhere(summary: dict[str, Any]) -> None:
    """The start page says so, from these findings."""
    found = findings(group(summary, "new")["changes"], "full_v2")
    better = {"waktu": "better", "sumber": "better", "terkini": "better"}
    assert found == better | {"periode": "not shown"}
    large = next(models.systems for models in words.MODEL_SETS if models.id == "27b")
    mine = [row for row in group(summary, "new")["changes"] if row["system"] in large]
    assert findings(mine, "full_v2") == better | {"periode": "worse"}
    rows = [{"name": "waktu", "setup": "full", "low": 0.1, "high": 0.3}]
    assert findings(rows, "full") == {"waktu": "better"}
    assert findings([*rows, {**rows[0], "low": -0.1}], "full") == {"waktu": "not shown"}
    assert findings([{**rows[0], "low": -0.3, "high": -0.1}], "full") == {"waktu": "worse"}


# --- Only fair comparisons ------------------------------------------------------------------


def test_runs_with_and_without_sources_are_never_in_one_group(summary: dict[str, Any]) -> None:
    """In a closed run "I don't know" is right for a recent fact, in a layer run it is wrong."""
    home = {run["id"]: run["group"] for run in summary["runs"]}
    assert len(home) == len(summary["runs"])
    for manifest in RESULTS_DIR.rglob("manifest.json"):
        content = json.loads(manifest.read_text(encoding="utf-8"))
        assert (home[content["run_id"]] != "alone") == (content["mode"] == "layer")
        folder = {Path(name).parent.name for name in content["items_file_hashes"]}
        assert (home[content["run_id"]] == "new") == (folder == {"heldout"})
    for found in summary["groups"]:
        assert {home[run["run_id"]] for run in found["runs"]} == {found["id"]}


def test_models_of_two_sizes_are_apart(summary: dict[str, Any]) -> None:
    """A difference between them could come from the size or from the compression."""
    assert [m["id"] for m in summary["model_sets"]] == [m.id for m in words.MODEL_SETS]
    assert len(words.SYSTEM_NAMES) == sum(len(m.systems) for m in words.MODEL_SETS)
    home = {system["id"]: system["set"] for system in summary["systems"]}
    assert home == {system: m.id for m in words.MODEL_SETS for system in m.systems}
    compression: dict[str, set[str]] = {}
    for path in RESULTS_DIR.rglob("manifest.json"):
        content = json.loads(path.read_text(encoding="utf-8"))
        name = home[content["system"]["system_id"]]
        compression.setdefault(name, set()).add(content["quantization"])
    assert compression == {"9b": {"Q8_0"}, "27b": {"Q4_K_M"}}
    for models in words.MODEL_SETS:
        assert {name.split()[-1] for name in models.systems.values()} == {f"{models.billions}B"}


def test_old_and_new_questions_are_apart(summary: dict[str, Any], built: Built) -> None:
    first = {item.id for item in load_items(ITEMS_DIR)}
    new = {item.id for item in load_items(HELDOUT_DIR)}
    home = {run["id"]: run["group"] for run in summary["runs"]}
    for question in read(built, "questions"):
        assert question["id"] in (new if question["set"] == "new" else first)
        groups = {home[summary["runs"][a[0]]["id"]] for a in question["answers"]}
        assert groups == {"new"} if question["set"] == "new" else groups <= {"first", "alone"}


def test_changes_are_only_given_against_the_same_questions_without_the_layer(
    summary: dict[str, Any],
) -> None:
    assert group(summary, "alone")["changes"] == []
    assert {g.id for g in GROUPS if g.layer} == {"new", "first"}
    for name in ("new", "first"):
        runs = group(summary, name)["runs"]
        assert {run["system"] for run in runs if run["setup"] == "base"} == set(words.SYSTEM_NAMES)


def test_real_and_made_up_companies_are_apart(summary: dict[str, Any]) -> None:
    for run in group(summary, "first")["runs"]:
        real, made_up = run["companies"]["real"], run["companies"]["made_up"]
        assert real["n"] + made_up["n"] == run["categories"]["periode"]["n"]
    assert all(run["companies"]["real"] is None for run in group(summary, "new")["runs"])


def test_the_examples_are_the_first_new_question_of_each_kind(summary: dict[str, Any]) -> None:
    new = sorted(item.id for item in load_items(HELDOUT_DIR))
    kinds = [found for found in words.CATEGORY_NAMES if any(i.startswith(found) for i in new)]
    assert summary["examples"] == [
        next(i for i in new if i.startswith(f"{kind}-")) for kind in kinds
    ]


# --- What a run needs before it is shown ----------------------------------------------------


@pytest.fixture
def one_run(tmp_path: Path) -> Path:
    source = next((RESULTS_DIR / BASELINE_RUN).iterdir())
    return Path(shutil.copytree(source, tmp_path / BASELINE_RUN / source.name))


def edit(path: Path, change: dict[str, Any]) -> None:
    content = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps(content | change), encoding="utf-8")


def test_one_run_is_enough_for_a_site(one_run: Path, tmp_path: Path) -> None:
    built = build_site([one_run], tmp_path / "site")
    assert built.counts["runs"] == 1
    assert [found["id"] for found in read(built, "summary")["groups"]] == ["alone"]


def test_a_run_on_other_questions_is_refused(one_run: Path, tmp_path: Path) -> None:
    edit(one_run / "manifest.json", {"items_file_hashes": {"data/items/waktu.jsonl": "0" * 64}})
    with pytest.raises(SiteError, match="another version of data/items/waktu.jsonl"):
        build_site([one_run], tmp_path / "site")
    assert not (tmp_path / "site").exists()


def test_a_run_that_names_no_questions_is_refused(one_run: Path, tmp_path: Path) -> None:
    edit(one_run / "manifest.json", {"items_file_hashes": {}})
    with pytest.raises(SiteError, match="which one set of questions"):
        build_site([one_run], tmp_path / "site")


def test_an_unknown_problem_needs_a_name_first(one_run: Path, tmp_path: Path) -> None:
    scores = one_run / "scores.jsonl"
    first, *rest = scores.read_text(encoding="utf-8").splitlines()
    row = json.loads(first) | {"failure_tags": ["brand_new_tag"]}
    scores.write_text("\n".join([json.dumps(row), *rest]), encoding="utf-8")
    with pytest.raises(SiteError, match="no name in site/words.py for brand_new_tag"):
        build_site([one_run], tmp_path / "site")


def test_the_same_setup_twice_is_refused(one_run: Path, tmp_path: Path) -> None:
    twin = shutil.copytree(one_run, one_run.with_name("20990101-000000-twin"))
    assert len(find_runs([one_run.parent])) == 2
    edit(twin / "manifest.json", {"run_id": twin.name})
    with pytest.raises(SiteError, match="two runs of the same model and setup"):
        build_site([one_run.parent], tmp_path / "site")


def test_only_an_earlier_site_is_replaced(one_run: Path, tmp_path: Path) -> None:
    out = tmp_path / "site"
    build_site([one_run], out)
    (out / "old.txt").write_text("from the last build", encoding="utf-8")
    build_site([one_run], out)
    assert not (out / "old.txt").exists()
    (out / MARKER).unlink()
    with pytest.raises(SiteError, match="holds other files"):
        build_site([one_run], out)
    assert (out / "index.html").is_file()


def test_command(one_run: Path, tmp_path: Path) -> None:
    arguments = ["site", "build", "--runs", str(one_run), "--out", str(tmp_path / "site")]
    result = runner.invoke(app, arguments)
    assert result.exit_code == 0, result.output
    assert "answers from 1 runs" in result.output
    missing = runner.invoke(app, ["site", "build", "--runs", str(tmp_path / "nothing")])
    assert missing.exit_code == 1
    assert "no folder" in missing.output


# --- Names ----------------------------------------------------------------------------------


def test_everything_has_a_name() -> None:
    rows = re.findall(r"^\| `\w+` \|.*\| ([^|]+) \|$", SPEC.split("## 8.")[1], flags=re.M)
    tags = {tag for row in rows for tag in re.findall(r"`([a-z_]+)`", row)}
    assert set(words.PROBLEM_NAMES) == tags
    assert set(words.CHECK_NAMES) == CHECK_NAMES
    assert set(words.INTENT_NAMES) == set(get_args(Intent))
    setups = {path.stem for path in (CONFIGS_DIR / "layer").glob("*.yaml")}
    assert set(words.SETUP_NAMES) == setups | {"closed", "context"}
    for name in words.SYSTEM_NAMES:
        assert any(
            yaml.safe_load(path.read_text(encoding="utf-8"))["system_id"] == name
            for path in (CONFIGS_DIR / "systems").glob("*.yaml")
        )


# --- What is not published, and what cannot run ---------------------------------------------


def keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {key for part in value.values() for key in keys(part)}
    return {key for part in value for key in keys(part)} if isinstance(value, list) else set()


def texts(value: Any) -> list[str]:
    if isinstance(value, dict | list):
        parts = value.values() if isinstance(value, dict) else value
        return [text for part in parts for text in texts(part)]
    return [value] if isinstance(value, str) else []


def test_prompts_and_passages_stay_out(details: dict[str, Any]) -> None:
    assert not keys(details) & {"messages", "prompt", "passages", "chunk_id", "in_prompt"}


@pytest.mark.skipif(not (CORPUS_DIR / CHUNKS_FILE).is_file(), reason="the documents are private")
def test_no_document_text_is_on_the_site(details: dict[str, Any]) -> None:
    known = phrases({chunk.chunk_id: chunk.text for chunk in read_chunks(CORPUS_DIR)})
    copied = {
        (item_id, name)
        for item_id, detail in details.items()
        for text in texts(detail["answers"])
        for name in without_passages(text, known)[1]
    }
    assert not copied


class Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tags: list[tuple[str, dict[str, str | None]]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append((tag, dict(attrs)))


def test_the_page_loads_only_its_own_files() -> None:
    page = Page()
    page.feed((TEMPLATES / "index.html").read_text(encoding="utf-8"))
    policy = next(
        a["content"] or ""
        for tag, a in page.tags
        if tag == "meta" and a.get("http-equiv") == "Content-Security-Policy"
    )
    assert "default-src 'none'" in policy and "unsafe" not in policy
    for tag, attributes in page.tags:
        assert not any(name.startswith("on") or name == "style" for name in attributes), tag
        if tag in ("script", "link", "img"):
            address = attributes.get("src") or attributes.get("href") or ""
            assert address.startswith("data:") or (TEMPLATES / address).is_file()
        if attributes.get("target") == "_blank":
            assert attributes["rel"] == "noopener noreferrer"


def test_answers_of_models_are_only_set_as_text() -> None:
    script = (TEMPLATES / "app.js").read_text(encoding="utf-8")
    for risky in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
        assert risky not in script
    # No address of another site, besides the SVG namespace and the hint for opening it locally.
    known = ("http://www.w3.org/2000/svg", "http://localhost:8000")
    assert {a for a in re.findall(r"https?://[\w./:]+\w", script)} == set(known)


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_the_script_is_valid() -> None:
    check = subprocess.run(["node", "--check", str(TEMPLATES / "app.js")], capture_output=True)
    assert check.returncode == 0, check.stderr


def test_the_explanation_matches_the_project() -> None:
    """The figures in the text of the page are the ones in the repository."""
    text = " ".join((TEMPLATES / "index.html").read_text(encoding="utf-8").split())
    agreement = (RESULTS_DIR / "v0.1-labels" / "agreement.md").read_text(encoding="utf-8")
    compared, same = re.search(r"^(\d+) answers labelled, (\d+) with", agreement).groups()  # type: ignore[union-attr]
    kappa = re.search(r"95% CI: ([\d.]+)", agreement).group(1)  # type: ignore[union-attr]
    assert f"agreed on {same} of the {compared} that" in text
    assert f"(Cohen's kappa {kappa})" in text
    # The list in configs/corpus.yaml is longer: some of its documents could not be fetched.
    library = re.search(r"The library holds (\d+) documents", RESULTS).group(1)  # type: ignore[union-attr]
    assert f"library of {library} official documents" in text
    assert f"<code>{EXTRACTOR_MODEL}</code>" in text and f"<code>{JUDGE_MODEL}</code>" in text


def test_links_come_from_the_publish_config(summary: dict[str, Any]) -> None:
    config = load_publish_config()
    assert summary["links"] == {
        "github": config.github,
        "dataset": f"https://huggingface.co/datasets/{config.hf_dataset}",
    }


# --- Parts ----------------------------------------------------------------------------------


def test_right_answers_in_words() -> None:
    items = {item.id: item for item in [*load_items(ITEMS_DIR), *load_items(HELDOUT_DIR)]}
    assert right_answer(items["waktu-0001"])["answer"] == ["16 December 2026, 17:30 WIT"]
    assert right_answer(items["waktu-0004"])["answer"][0] == "Makassar: 10:00 WITA"
    assert right_answer(items["periode-0001"]) == {
        "answer": ["Rp4,65 triliun"],
        "not": [
            "Rp13,05 triliun: 9M-2026, kumulatif Januari–September",
            "Rp8,4 triliun: 1H-2026, semester I",
        ],
    }
    assert right_answer(items["format-0001"])["answer"] == ["2", "3"]
    assert right_answer(items["terkini-5001"])["answer"][0].startswith("Nobody can know this.")


def test_trace_in_steps() -> None:
    kept, dropped = ({"sentence": s, "supported": s == "A."} for s in ("A.", "B."))
    trace = {
        "intents": ["finance"],
        "tools": [
            {"tool": "search", "output": "1 passage"},
            {"tool": "calculator", "output": "Q3 = 5"},
        ],
        "retrieved": [
            {"number": 1, "publisher": "BPS", "published": None, "url": None, "chunk_id": "x-1"}
        ],
        "attempts": [
            {"output": "6", "problems": ["no"], "decisions": [dropped]},
            {"output": "A. B.", "problems": [], "decisions": [kept, dropped]},
        ],
        "used_attempt": 2,
        "removed_urls": ["https://example.org"],
    }  # fmt: skip
    found = steps(trace)
    assert [step["kind"] for step in found] == [
        "understood", "search", "calculator", "sent_back", "checked", "links_removed",
    ]  # fmt: skip
    assert found[1]["documents"] == [
        {"number": 1, "publisher": "BPS", "published": None, "url": None}
    ]
    assert found[4] == {"kind": "checked", "kept": 1, "dropped": ["B."]}
    idle = {"intents": [], "tools": [], "attempts": [{"decisions": []}], "used_attempt": 1}
    assert steps(idle | {"removed_urls": [], "retrieved": []}) == steps(None) == []
