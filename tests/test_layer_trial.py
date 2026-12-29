"""The trial of the sentence checker on known facts (`indoground verifier-trial`)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from layer_helpers import CORPUS, StubNli, chunk, pipeline
from typer.testing import CliRunner

from indoground.cli import app
from indoground.layer import cli as layer_cli
from indoground.layer.trial import CONTROLS, run_trial, trial_lines
from indoground.paths import SYSTEMS_DIR
from indoground.schema import Item

TRUE = "Inflasi tahunan pada Oktober 2030 sebesar 2,71 persen."


def item(number: int, question: str, fact: str, source: str, status: str = "ready") -> Item:
    return Item.model_validate(
        {
            "id": f"sumber-{number:04d}",
            "category": "sumber",
            "status": status,
            "question": question,
            "channel": "web",
            "now_utc": None,
            "context_docs": [],
            "gold": {"type": "facts", "key_facts": [fact], "acceptable_domains": ["go.id"]},
            "checks": ["facts_supported"],
            "modes": ["closed", "layer"],
            "as_of": "2030-11-10",
            "tags": [],
            "difficulty": 1,
            "provenance": {
                "method": "official_source",
                "sources": [
                    {"url": source, "title": "Rilis", "publisher": "Badan Contoh"},
                ],
                "verified_by": "tester",
                "verified_on": "2030-11-10",
            },
        }
    )


URL = "https://contoh.example/inflasi-oktober"
ASKED = "Berapa inflasi tahunan pada Oktober 2030? Sertakan sumber resmi."
GOOD = item(1, ASKED, TRUE, URL)


def test_a_true_fact_is_kept_and_compared_with_its_own_source() -> None:
    nli = StubNli()
    trial = run_trial(pipeline(nli), [GOOD])
    assert [r["item_id"] for r in trial.kept] == ["sumber-0001"] and not trial.rejected
    premises, claim = nli.asked[0]
    assert claim == TRUE and premises == [CORPUS[0].text]


def test_false_alarms_are_listed_with_the_reason() -> None:
    wrong_figure = item(2, ASKED, "Inflasi tahunan pada Oktober 2030 sebesar 9,99 persen.", URL)
    trial = run_trial(pipeline(StubNli(contradicted=["Inflasi"])), [GOOD, wrong_figure])
    assert not trial.kept
    assert [(r["item_id"], r["reason"]) for r in trial.rejected] == [
        ("sumber-0001", "contradiction"),
        ("sumber-0002", "number"),
    ]
    text = "\n".join(trial_lines(trial))
    assert "wrongly rejected: 2 of 2" in text
    assert "contradiction 0.95" in text and "9,99 persen" in text


def test_items_that_cannot_be_tested() -> None:
    elsewhere = item(3, ASKED, TRUE, "https://contoh.example/tidak-ada")
    draft = item(4, ASKED, TRUE, URL).model_copy(update={"status": "draft"})
    trial = run_trial(pipeline(), [elsewhere, draft])
    assert trial.not_found == ["sumber-0003"] and not trial.kept and not trial.rejected
    assert "not tested: sumber-0003" in "\n".join(trial_lines(trial))


def test_controls_show_whether_the_model_can_reject() -> None:
    assert run_trial(pipeline(StubNli()), [GOOD]).caught == 0
    strict = StubNli(contradicted=[claim for _, claim in CONTROLS])
    trial = run_trial(pipeline(strict), [GOOD])
    assert trial.caught == len(CONTROLS) == 3 and len(trial.kept) == 1


@pytest.mark.parametrize("stage", ["retrieval", "verifier"])
def test_needs_search_and_the_verifier(stage: str) -> None:
    with pytest.raises(ValueError, match="no search or no verifier"):
        run_trial(pipeline(**{stage: False}), [GOOD])


@pytest.fixture
def command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """The command with made-up items; the mock system runs with the figure test only."""
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    passages = [*CORPUS, chunk("gempa", "Gempa di Pulau Contoh berkekuatan 6,1.")]
    lines = "".join(c.model_dump_json() + "\n" for c in passages)
    (corpus / "chunks.jsonl").write_text(lines, encoding="utf-8")

    def call(items: list[Item], *options: str):
        monkeypatch.setattr(layer_cli, "load_items", lambda path: items)
        args = ["verifier-trial", "--system", str(SYSTEMS_DIR / "mock.yaml")]
        return CliRunner().invoke(app, [*args, "--corpus-dir", str(corpus), *options])

    return call


def test_command_writes_the_scores_and_fails_above_the_limit(command, tmp_path: Path) -> None:
    out = tmp_path / "new" / "trial.json"
    good = command([GOOD], "--out", str(out))
    assert good.exit_code == 0, good.output
    assert "wrongly rejected: 0 of 1" in good.output
    assert "WARNING: the checker caught none" in good.output  # no NLI model on this machine
    assert json.loads(out.read_text(encoding="utf-8"))["kept"][0]["fact"] == TRUE

    wrong = [item(n, ASKED, "Inflasi pada Oktober 2030 sebesar 9,99 persen.", URL) for n in (2, 3)]
    assert command([GOOD, *wrong]).exit_code == 0  # two are allowed
    strict = command([GOOD, *wrong], "--max-rejected", "1")
    assert strict.exit_code == 1 and "2 true sentences rejected" in strict.output
    assert "no sentence was tested" in command([]).output
