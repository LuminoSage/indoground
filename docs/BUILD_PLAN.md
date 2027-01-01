# IndoGround build plan (v0.1)

Eleven phases, done in order. For each phase: plan the work, build it with tests, run the acceptance
checks, then do the steps listed under "By hand". Commit after reviewing the diff.

Effort estimates: "Build" is coding and review time; "By hand" is manual data, labelling and ops work.

| Phase | Name | Build | By hand |
| --- | --- | --- | --- |
| 0 | Scaffold | 1 h | 0.5 h |
| 1 | Data model, validation, generators | 3 h | 3 h, then ongoing |
| 2 | Model adapters, prompts, runner | 3 h | 0.5 h |
| 3 | Extraction, checks, scoring, reports | 5 h | 1 h |
| 4 | Baseline runs on Kaggle | 1.5 h | 3 h |
| 5 | Corpus and retrieval | 3 h | 3 h |
| 6 | Grounding layer | 5 h | 1 h |
| 7 | Layer runs and ablations on Kaggle | 1 h | 3 h |
| 8 | Validation against your labels | 1 h | 3 h |
| 9 | Publish | 3 h | 1.5 h |
| 10 | Outreach pack | 1 h | 2 h |

---

## Phase 0 - Scaffold

Read first: SPEC sections 14 and 15.

Build:
- `pyproject.toml` for uv: Python 3.11, package `indoground` under `src/`, console script `indoground`,
  dependency groups per SPEC section 16 (core now; `layer` group declared but can stay empty until phase 5).
- Package skeleton matching SPEC section 15 with empty modules and docstrings.
- Typer CLI with subcommands stubbed: `data`, `gen`, `score`, `report`, `urls`, `runs`, `corpus`, `answer`,
  `label`, `site`. Each stub prints "not implemented yet" and exits 2.
- `.gitignore` (runs/, data/cache/, data/corpus/, .env, *.gguf, .venv/, site/), `.env.example`, `LICENSE`
  (Apache-2.0), `DATA_LICENSE` (CC BY 4.0 notice), README skeleton.
- `.github/workflows/ci.yml` and `secrets-scan.yml` (SPEC 14.1). CI runs only what exists so far.
- One smoke test that imports the package and runs `indoground --help`.
- Move the starter files: keep `data/seed/`, `data/reference/`, `docs/` as they are.

Acceptance checks:
- `uv sync` succeeds.
- `uv run indoground --help` lists all subcommands.
- `uv run pytest -q` passes.
- `uv run ruff check . && uv run ruff format --check .` are clean.

By hand: create the empty GitHub repo `indoground`, push, confirm the CI run is green.

Commit: `phase 0: scaffold`

---

## Phase 1 - Data model, validation, generators

Read first: SPEC sections 3 and 4, `docs/DATA_GUIDE.md`.

Build:
- `schema.py`: every model in SPEC section 3 with validators.
- `io.py`: read and write JSONL with stable key order; file hashing.
- `indoground data validate [--strict]` implementing every rule in SPEC 3.5, with clear error messages
  that name the item id and the rule.
- `indoground data stats`: counts by category, status, method, channel, tag.
- Loaders for `data/reference/zones_by_province.csv` and `cities.csv`.
- Generators (each writes items with `method: computed`, `verified_by: code`, `generator` set):
  - `gen/waktu.py`: 35 items. Mix of local date and time from `now_utc`, and conversions between zones.
    Must include day rollover, year rollover (31 Dec to 1 Jan), West and Central Kalimantan (WIB, a common error),
    Nusantara (IKN, WITA), and the six Papua provinces (WIT). Vary phrasing: formal, casual, slang.
  - `gen/format.py`: 30 items on the `plain_text` channel: quadratics with integer and fractional roots,
    percentages and discounts in rupiah, area and volume with units, simple interest. Gold computed in code.
  - `gen/periode_synthetic.py`: 20 items with fictional companies whose names end in `(fiktif)`. Each item has
    context docs with half-year, nine-month and prior-year figures, and asks for a quarter, a YoY growth rate or a
    QoQ change. Include distractors (the nine-month value when the quarter is asked; a value off by 1,000x).
- `indoground data import-seed` copies `data/seed/items.seed.jsonl` into the category files, keeping `status`.
- Tests: every generator's gold is recomputed independently in the test (not by calling the generator's own
  helper), and so is the gold of every `ready` seed item in `data/seed/items.seed.jsonl`; validator tests cover
  each rule with one failing fixture per rule.

Acceptance checks:
- `uv run indoground data validate` passes (drafts allowed without `--strict`).
- `uv run indoground data stats` shows waktu 35, format 30, periode 20 synthetic plus seeds.
- `uv run pytest -q` passes with at least 25 tests.

By hand (starts now, continues through phase 5):
- Read 20 random generated questions aloud. Fix any that no Indonesian would say.
- Write 10 real `periode` items, 30 `sumber` and 25 `terkini` items following `docs/DATA_GUIDE.md`.
  Verify each against the official source, then set `verified_by`, `verified_on`, `as_of`, `status: ready`.

Commit: `phase 1: data model, validation, generators`

---

## Phase 2 - Model adapters, prompts, runner

Read first: SPEC sections 5, 6 and 7.

Build:
- `models/base.py`, `models/mock.py`, `models/ollama.py`, `models/openai_compat.py`, `models/anthropic.py`.
- `MockModel` answers: correct answers for half the items; for the rest, deliberate failures that later checks
  must catch (UTC time as local, nine-month value for a quarter, raw LaTeX in plain text, an invented URL,
  a confident wrong answer to a `terkini` item).
- Prompt templates in `prompts/` and a builder that applies SPEC section 5 exactly, including `system_role: merge`.
- `runner.py` and `indoground gen` per SPEC section 7: caching by prompt hash, resume, retries, manifest,
  the `runs/LATEST` pointer file. `indoground runs pack|unpack`.
- System configs: `mock.yaml`, `local_tiny.yaml` (a tiny Ollama model for laptop smoke tests),
  `sahabat9b_q8.yaml`, `gemma2_9b_q8.yaml`, `sealion3_9b_q8.yaml`. Look up and pin the exact Hugging Face
  GGUF repos and Q8_0 files for the last three; leave `model_file_sha256: null`.
- Tests: prompt builder snapshots (closed, context, merge vs native), cache hit and miss, resume after a
  simulated crash, manifest fields.

Acceptance checks:
- `uv run indoground gen --system configs/systems/mock.yaml --mode closed --limit 10` writes 10 generations.
- Running it again writes 0 new generations.
- `uv run pytest -q` passes.

By hand: install Ollama on your laptop, pull a tiny model, and run
`uv run indoground gen --system configs/systems/local_tiny.yaml --mode closed --limit 5` once.
Set up Anthropic access for the extractor and judge: `ant auth login`, or `ANTHROPIC_API_KEY` in `.env`.

Commit: `phase 2: adapters, prompts, runner`

---

## Phase 3 - Extraction, checks, scoring, reports

Read first: SPEC sections 8, 9 and 10.

Build:
- `parse_id.py` with exhaustive tests for Indonesian numbers, money, percentages, times, dates and zones.
- `extract.py`: regex first; LLM extractor fallback via `AnthropicModel` with the JSON schema in SPEC 9;
  cached in `data/cache/extract.jsonl`; disabled in tests (use fixtures).
- `judge.py` for `facts_supported`, with the rubric in SPEC 9; cached; disabled in tests.
- Every check in SPEC section 8 under `checks/`, registered by name.
- `scoring.py` with the rules in SPEC 10; `stats.py` with bootstrap CIs and paired differences (seeded).
- `indoground score --run <id>` writes `scores.jsonl`; `indoground report` per SPEC 13; `indoground urls check`.
- Golden fixtures: at least 3 per check (pass, fail, edge case), built from MockModel outputs.

Acceptance checks:
- `uv run pytest -q` passes with at least 60 tests in total.
- Scoring the mock run gives exactly the verdicts listed in `tests/fixtures/mock_expected.json`.
- `uv run indoground report --runs latest --out reports/mock` writes `report.md` with a table per category.

By hand: read 10 scored mock items next to their outputs and confirm each verdict is what you would give.

Commit: `phase 3: extraction, checks, scoring, reports`

---

## Phase 4 - Baseline runs on Kaggle

Read first: SPEC sections 6 and 14.3.

Build:
- `notebooks/kaggle_generate.ipynb` per SPEC 14.3, parameterized by a list of system configs and modes.
- `notebooks/kaggle_score.ipynb` per SPEC 14.3: scores the runs with Kaggle's free AI quota.
- `scripts/pull_models.sh`: pulls each pinned model with Ollama and prints its sha256 for the config.
- Five sanity prompts (one per category) printed after each model loads, so a broken chat template is
  caught before the full run.

By hand:
- In Kaggle: verify your phone number, create a notebook from the file, turn on Internet and a GPU (T4 x2 or P100).
- Run the three systems in `closed` mode on all ready items, plus `context` mode on `periode`.
- Score them with `kaggle_score.ipynb`, download its zip and unzip it in the repo folder. With an API key,
  the packed runs can be scored locally instead: `urls check`, `score` and `report`.
- Copy the runs to `results/v0.1-baseline/` and fill in each `model_file_sha256`.

Acceptance checks:
- Three complete runs with 0 unrecovered errors.
- Every manifest has a model sha256 and quantization.
- `reports/baseline/report.md` exists and shows all five categories for three systems.

Commit: `phase 4: baseline results`

---

## Phase 5 - Corpus and retrieval

Read first: SPEC sections 11 (retrieval) and 12.

Build:
- `configs/corpus.yaml` schema and loader; `configs/sources_allowlist.yaml` checks.
- `corpus fetch` for official pages, BMKG JSON feeds and the BPS WebAPI (key from `BPS_API_KEY`); documents saved
  by hand are read from `data/corpus/raw/`.
- Text extraction, chunking with metadata, BM25 and `BAAI/bge-m3` indexes, reciprocal rank fusion.
- `notebooks/kaggle_index.ipynb` per SPEC 14.3: makes the `bge-m3` vectors, which the laptop cannot.
- `indoground corpus build`, `indoground corpus search "<query>" [--k 5]`.
- Retrieval evaluation: for items whose sources are in the corpus, recall@5 of the right source document.

Acceptance checks:
- `uv run indoground corpus search "pendapatan Indosat kuartal III 2026"` returns an Indosat document in the top 3
  (after you add Indosat's report).
- Retrieval report prints recall@5; target at least 0.8 on evidence-linked items, report the actual number.
- Tests use a tiny fixture corpus and run offline.

By hand: save the documents that `corpus fetch` lists as `manual`, such as Indosat's Q3 2026 report; register for a BPS WebAPI key; set the snapshot date.

Commit: `phase 5: corpus and retrieval`

---

## Phase 6 - Grounding layer

Read first: SPEC section 11.

Build:
- `layer/router.py`, `clock.py`, `retrieval.py` (wraps phase 5), `period.py`, `verifier.py`, `formatter.py`,
  `pipeline.py`, each switchable by `configs/layer/*.yaml` (base, clock, clock_formatter, retrieval_verifier, full).
- `prompts/layer.txt` per SPEC 11 step 5.
- Runner support for `--mode layer --layer configs/layer/full.yaml`, storing traces.
- `indoground answer` per SPEC 11.
- Tests: clock (every province, rollovers), period guard, formatter golden cases (LaTeX to Unicode),
  verifier with a stub NLI model, router rules.

Acceptance checks:
- `uv run indoground answer "Sekarang jam berapa di Jayapura?" --system configs/systems/mock.yaml --now 2026-12-16T08:30:00Z --trace`
  shows the clock tool output `17.30 WIT` in the trace.
- Layer mode works end to end on the mock system.
- `uv run pytest -q` passes.

Commit: `phase 6: grounding layer`

---

## Phase 7 - Layer runs and ablations on Kaggle

Build: extend the notebook to run layer configs; add `report --compare` for paired deltas with CIs.

By hand: run Sahabat-AI 9B with the five layer configs, and the full layer on the two comparison models if quota
allows. Score, report, and copy results to `results/v0.1-layer/`.

Acceptance checks: the report shows per-category change from `base` to each config with 95% CIs, and failure tag
counts before and after.

Commit: `phase 7: layer results`

---

## Phase 8 - Validation against your labels

Build: `indoground label export --runs ... --n 50 --stratify category,system` (CSV with output, gold and an empty
verdict column), `indoground label agree --labels <csv>` (Cohen's kappa, confusion matrix, list of disagreements).

By hand: label the 50 outputs without looking at the automated verdict. Review every disagreement: if the rule was
wrong, fix it with a new test and rescore (no regeneration).

Added while building (SPEC 4 and 11): the scorer was checked on answers outside the label sample first; 70 held-out
questions; layer 0.2, frozen before it saw them.
- By hand: confirm the 15 factual held-out questions against their official pages.
- Run `kaggle_layer.ipynb` (three models), then `kaggle_score.ipynb` with `REPORT = "reports/layer-v2"` and
  `COMPARE = "base"`. Publish the result, better or worse.

Acceptance checks: kappa reported in `docs/RESULTS.md` with the confusion matrix; all rule fixes have tests.

Commit: `phase 8: validation`

---

## Phase 9 - Publish

Read first: SPEC sections 13 and 14.

Build:
- `site/` builder per SPEC 13; open `site/index.html` locally to check.
- `scripts/publish_hf.py`: uploads items and results to the dataset repo and the site to the static Space.
- `docs/DATASET_CARD.md`: motivation, composition, collection process, verification, licenses, limitations
  (open model not app, Q8_0 quantization, snapshot date, small size, Indonesian only).
- Final README: the problem with the Bisnis.com evidence, results table, how the layer works, how to run on any
  model including the 70B, limitations, citation. `CITATION.cff`.
- `.github/workflows/publish.yml`.

By hand: create the Hugging Face dataset repo and a static Space, name `publish.yml` as the trusted publisher of
both (SPEC 14.2; this replaces the stored `HF_TOKEN` of the first plan), run the publish workflow, make the Kaggle
notebook public, tag `v0.1.0`.

Acceptance checks: the Space URL loads the explorer; the dataset viewer shows items; CI is green on the tag.

Commit: `phase 9: publish v0.1.0`

---

## Phase 10 - Outreach pack

Build: `docs/memo.md` (one page: problem, three numbers, what the layer fixed, what you would do in a three-month
internship), a two-minute video script, and a LinkedIn post in English and Indonesian.

By hand: record the video, export the memo to PDF, send outreach wave 1 to GoTo and Indosat engineers.

Commit: `phase 10: outreach pack`

---

## Phase 11 - Layer 0.3: company figures

Read first: SPEC sections 4 (company reports for layer 0.3) and 11.

Why: with layer 0.2, `periode` got worse on the held-out questions. Where the calculator could read the report, all 30
answers of the five models are right (18 without a layer). Where it could not, 7 of 70 are (32 without a layer).

Steps, in this order:

1. Questions first: `data/heldout_companies/`, written and locked before any layer code changes.
2. Build `configs/layer/full_v3.yaml`. Code reads more styles of report. When it cannot, the model copies the figures
   with the words around them, and code accepts a figure only if those words are in the report. Code does every sum, in
   any direction. "Not found" is right only when the figures are missing. Every switch is off by default: `full_v2`
   stays as it is, and a replay shows that answers to other questions do not change.
3. Trial on Kaggle with known questions only, one 9B and one 27B model. Then freeze the layer.
4. Run all five models on the new questions (`base`, `full_v2`, `full_v3`) and `full_v3` on the known `periode` questions.
5. Publish the result, better or worse.

Acceptance checks: the new questions match their checksum and are older than the layer code in git; the replay shows no
other change; the report shows `base`, 0.2 and 0.3 side by side with 95% CIs, questions with an answer apart from traps.

Commits: `phase 11: 40 new company questions, locked before layer 0.3`, `phase 11: layer 0.3`, `phase 11: results`
