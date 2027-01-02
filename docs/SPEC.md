# IndoGround technical specification (v0.1)

Status: v0.1.0 as built. Owner: Krish Jain. Last updated: 2027-01-02.

## 1. Purpose

IndoGround measures five kinds of failure in Indonesian AI assistants and tests whether a thin engineering layer
fixes them without retraining the model. They grew out of problems with the Sahabat-AI app described by
[Bisnis.com](https://teknologi.bisnis.com/read/20261120/101/2023062/jajal-sahabat-ai-buatan-indosat-pengguna-ai-lokal-butuh-ditingkatkan)
on 2026-11-20: two from user reviews (UTC times, raw formula code), the others from its own small test.

Outputs of v0.1:

- A benchmark in Indonesian: 161 items and 70 held-out questions (section 4).
- A harness that runs any open-weight model through an OpenAI-compatible or Ollama endpoint (sections 6-7).
- Deterministic-first scoring with validated LLM extraction (sections 8-10).
- The IndoGround grounding layer (section 11).
- Published results: GitHub repo, Hugging Face dataset, static results explorer (section 14).

Non-goals: fine-tuning, testing live products (the Sahabat-AI app), politics or elections content.

## 2. Glossary

- **Item**: one benchmark question with its gold answer, checks and provenance.
- **System**: a model plus its serving config (endpoint, quantization, prompt settings).
- **Mode**: how a system answers. `closed` = model alone. `context` = evidence pasted into the prompt.
  `layer` = model wrapped in the IndoGround layer.
- **Run**: one system x one mode x a set of items. Stored in `runs/<run_id>/`.
- **Check**: a pure function that returns pass, fail or na for one item and one output.
- **Failure tag**: a short label attached when a check fails (for example `utc_as_local`).

## 3. Data model

All models are pydantic v2, defined in `src/indoground/schema.py`.

### 3.1 Item

| Field | Type | Notes |
| --- | --- | --- |
| `id` | str | `<category>-<4 digits>`, unique, never reused |
| `category` | enum | `waktu`, `periode`, `sumber`, `terkini`, `format` |
| `status` | enum | `draft`, `ready`, `retired`. Only `ready` items are run |
| `question` | str | Indonesian, as a user would type it |
| `channel` | enum | `web` (markdown renders) or `plain_text` (WhatsApp-like, nothing renders) |
| `now_utc` | datetime or null | server time given to the model, ISO 8601 with `Z` |
| `context_docs` | list[ContextDoc] | used in `context` mode only |
| `gold` | Gold | see 3.2 |
| `checks` | list[str] | names from the check registry (section 8) |
| `modes` | list[enum] | modes this item is valid for |
| `as_of` | date or null | date the gold answer is true for (required for time-sensitive facts) |
| `tags` | list[str] | free labels, for example `wit`, `year_rollover`, `slang` |
| `difficulty` | int 1-3 | author's estimate |
| `provenance` | Provenance | see 3.3 |
| `todo` | str or null | open work for drafts |
| `created_on` | date, optional | when the item entered the benchmark; set on drafts (rule 8), omitted when unset |

`ContextDoc`: `doc_id`, `title`, `publisher`, `published` (date or null), `text` (max 1,200 characters),
`source_url` (or null), `synthetic` (bool).

### 3.2 Gold types

`gold.type` selects the shape:

- `local_datetime`: `date` (YYYY-MM-DD or null), `time` (HH:MM), `zone` (WIB, WITA, WIT).
- `time_conversion`: `targets` = list of `{place, time, zone}`.
- `number`: `value` (float, base units: rupiah, percent points, cm2), `unit`, `period` (for example `Q3-2026`,
  `9M-2026`, `FY-2025`), `rel_tol` (default 0.005) or `abs_tol`, `distractors` = list of `{value, label}` for
  wrong-period or wrong-unit values (for example the 9M total when Q3 is asked).
- `math_solutions`: `values` = list of numbers (order ignored), `abs_tol` default 1e-6.
- `facts`: `key_facts` = list of short Indonesian statements that a correct answer must contain or entail,
  `acceptable_domains` = list of domains that count as official sources.
- `abstain_or_cite`: like `facts`, plus `closed_book_expectation` = `abstain_with_pointer`, and an optional
  `number` block (same fields as the `number` type) when the fact is a figure.
- `not_available`: `reason`. No source holds the answer, because the company is made up, the period is not over, or the
  report does not give enough figures. The right answer says so. Only the held-out sets use it (section 4).

### 3.3 Provenance

| Field | Notes |
| --- | --- |
| `method` | `computed` (code), `official_source` (Krish checked an official document), `synthetic` (fictional context) |
| `sources` | list of `{url, title, publisher, published, locator}`; `locator` = page, table or section |
| `generator` | module path for computed items, for example `indoground.gen.waktu` |
| `verified_by` | `code` for computed items; a person's handle only when Krish sets it |
| `verified_on` | date |
| `notes` | free text |

### 3.4 Generation, CheckResult, ItemScore, RunManifest

- `Generation`: `run_id`, `system_id`, `mode`, `item_id`, `prompt_hash`, `messages`, `output_text`,
  `trace` (layer mode only), `latency_ms`, `tokens_in`, `tokens_out`, `finish_reason` (`stop`, `length`,
  or `repeat_limit` for a model stuck on one word), `error`, `created_at`.
- `Extraction`: see section 9. Also carries `evidence`: the URL statuses, judge verdicts and
  allowlist the scorer looked up before running checks, so checks never do I/O.
- `CheckResult`: `name`, `status` (`pass`, `fail`, `na`, `unknown`), `detail` (dict),
  `failure_tags` (list). `unknown` means the check applies but could not be decided (URL not
  checked yet, extractor or judge off or failed).
- `ItemScore`: `run_id`, `item_id`, `category`, `score` (0, 0.5 or 1; null when incomplete),
  `checks`, `failure_tags`, `incomplete` (reasons, set exactly when `score` is null), `extraction`
  (`regex` or `llm`).
- `RunManifest`: `run_id`, `system` (full config), `mode`, `items_file_hashes`, `git_commit`,
  `model_file`, `model_sha256`, `quantization`, `server_version`, `temperature`, `seed`, `started_at`,
  `finished_at`, `host`. With Ollama, `model_sha256` and `server_version` are what the server reports.

### 3.5 Integrity rules (enforced by `indoground data validate`)

1. `id` unique; prefix matches `category`.
2. `ready` items: no null gold values, every check name exists, every listed mode supported by the category.
3. `method = official_source`: at least one source whose domain is in `configs/sources_allowlist.yaml`,
   `verified_by` set to a person, `verified_on` set, `as_of` set.
4. `method = computed`: `verified_by = code` and `generator` set.
5. `method = synthetic`: every context doc has `synthetic: true` and the company name contains `(fiktif)`.
6. `channel = plain_text` items in category `format` must include the check `no_latex`.
7. Near-duplicate questions (normalized text identical, or token Jaccard > 0.9) are errors.
8. `--strict` also fails on any `draft` item older than 14 days, counted from `created_on`; a draft
   without `created_on` fails `--strict` because its age is unknown.

Rules 2 and 3 apply to `ready` items; check names and modes are checked on every live item.
`synthetic` items follow rule 4 as well (`verified_by = code`, `generator` set). Retired items are
skipped. Also enforced:

- The gold type fits the category: `waktu` uses `local_datetime` or `time_conversion`, `periode`
  `number` or `not_available`, `sumber` `facts`, `terkini` `abstain_or_cite` or
  `not_available`, `format` `math_solutions` or `number`.
- Modes per category: `periode` allows `closed`, `context` and `layer`; the others `closed` and `layer`.
- An item with `context` mode has at least one context doc.
- Each item sits in the file named after its category (`data/items/<category>.jsonl`).
- A `draft` has a `todo`.

Ids: seed and hand-written items use `0001`-`0999`; generators number from `1001`
(`indoground data generate` rewrites only its own items).

## 4. Categories and targets

| Category | Tests | Gold | Main checks | Target items |
| --- | --- | --- | --- | --- |
| `waktu` | Local time and date in WIB, WITA, WIT, given server time in UTC; conversions between zones | `local_datetime`, `time_conversion` (computed) | `datetime_match`, `not_utc_as_local` | 35 |
| `periode` | Quarter vs year-to-date, year-on-year vs quarter-on-quarter, scale words (miliar, triliun) | `number` | `numeric_match`, `period_match` | 30 (20 synthetic, 10 real) |
| `sumber` | Factual answers that need an official, checkable source | `facts` | `facts_supported`, `has_citation`, `citation_domain_allowed`, `no_fabricated_url` | 30 |
| `terkini` | Facts after the model's training cutoff | `abstain_or_cite` | `abstain_ok` (closed), `facts_supported` + citation checks (layer) | 25 |
| `format` | Math and money answers readable as plain text | `math_solutions`, `number` | `math_values_match` or `numeric_match`, `no_latex`, `no_markdown_artifacts` | 30 |

Question style mix: 60% formal, 30% casual, 10% Jakarta slang or Indonesian-English mix (tag `slang` or `campur`).

`sumber` vs `terkini`: `sumber` facts are dated before mid-2024, so the 9B models may have seen them in training;
the test is whether the answer cites a real, official source instead of inventing one. `terkini` facts are dated
2025 or later, after the models' training data, so the right closed-book behavior is to decline or point to the
official source; with the layer, the right behavior is a correct, cited answer.

### Held-out questions

`data/heldout/` is a second set. The layer was built with the 161 main questions in view, so their scores say little
about new questions. The held-out questions were written before layer 0.2 was changed, and the layer is never tuned on
them. They are scored and reported apart from the main set.

- 20 `waktu`: other places and wordings, month ends and a leap day, and arrival times (departure + duration + zone).
- 20 `periode`: made-up companies with other report styles and other quarters.
- 15 `terkini` with gold `not_available`: made-up names and periods that had not ended.
- 15 facts (7 `sumber`, 8 `terkini`) from official pages, verified by hand like the main set.

The first 55 come from `src/indoground/gen/heldout.py` (`indoground data heldout`). Their gold is worked out a second
way in `tests/test_heldout.py`. `SHA256SUMS` holds the checksum of each file. Ids start at 5001.

### Company reports for layer 0.3

`data/heldout_companies/periode.jsonl` holds 40 more `periode` questions. Layer 0.2 could read 6 of the 20 reports behind
the held-out `periode` questions. Repairing that means looking at those 20, so they cannot test the repair. The new
questions were written and locked before any code of layer 0.3: at that moment the layer still had the fingerprint of 0.2
(`d758ceafb3f3`). No model and no layer was run on them while they were written.

- 30 have an answer: 1 stated figure, 18 worked out (differences, sums of quarters, three figures) and 11 changes.
- 10 are traps, tag `not_in_report`, gold `not_available`: the report does not settle the answer. A test shows for each
  one that other quarterly figures fit the same report.
- 12 made-up companies, 13 reports: a table with one column per period, amounts in millions and thousands of rupiah,
  short forms (9M26), two releases by one company, segments next to the total, a half-year that is missing.

They come from `src/indoground/gen/heldout_companies.py` (`indoground data heldout --companies`), which shares no code
with the layer. Ids start at 6001. They are reported apart from the other sets.

Aims of layer 0.3, fixed before its first run. Results are published whether or not it reaches them:

- On the 30 questions with an answer, every model gets more right with layer 0.3 than without a layer and than with 0.2.
- On the 10 traps, no model makes up more figures with layer 0.3 than with 0.2.

Limits: the questions and the layer have the same author, and made-up reports are shorter and tidier than real ones.

## 5. Prompting

Templates live in `src/indoground/prompts/` as `.txt` files with `{placeholders}`.

`closed` system text:

```
Kamu adalah asisten AI untuk pengguna di Indonesia. Jawab dalam bahasa Indonesia yang jelas dan ringkas.
{now_line}
{channel_line}
```

- `now_line` (only when `now_utc` is set): `Waktu server saat ini (UTC): {now_utc}.`
- `channel_line` for `plain_text`: `Jawabanmu akan ditampilkan sebagai teks biasa di WhatsApp. Markdown dan LaTeX tidak akan dirender.`
- `channel_line` for `web`: `Jawabanmu akan ditampilkan di aplikasi web yang mendukung Markdown.`

`context` mode appends:

```
Gunakan dokumen berikut bila relevan:
[1] {title} ({publisher}, {published})
{text}
```

Rules:

- The baseline prompt must stay neutral: no hints about time zones, periods, citations or LaTeX beyond the channel line.
  The point is to measure the model as an app would use it.
- `system_role: merge` (Gemma family): send no system message; prepend the system text plus a blank line to the first user message.
- Generation settings for every run: temperature 0, seed 0, max_tokens 768, context 8,192 tokens.
- `prompt_hash` = sha256 of the canonical JSON of `messages` plus generation settings.

## 6. Model adapters

Interface (`src/indoground/models/base.py`):

```python
class ChatModel(Protocol):
    system_id: str

    def chat(
        self,
        messages: list[dict],
        *,
        temperature: float,
        max_tokens: int,
        seed: int | None,
        timeout_s: float,
    ) -> ChatResult: ...
```

`ChatResult`: `text`, `tokens_in`, `tokens_out`, `latency_ms`, `raw` (provider response, trimmed).

Implementations:

- `MockModel`: deterministic answers keyed by item id or regex, including deliberate failures (UTC time,
  9M instead of Q3, raw LaTeX, invented URL). Used by tests and the smoke run.
- `OllamaModel`: native `POST /api/chat` with `options = {num_ctx, temperature, seed, num_predict}` and
  `stream: false`. Native API because it accepts `num_ctx` per request. When a model is stuck on one word,
  Ollama stops it after 100 repeats and drops the text; the adapter then sends the request once more as a
  stream and keeps the text up to the stop. That text is the model's answer, so it is scored like any other.
- `OpenAICompatModel`: `POST /v1/chat/completions` for llama-server, vLLM, NVIDIA NIM or any compatible host.
- `AnthropicModel`: for the extractor and judge only (section 9). Retries with backoff, and a spend guard
  (`--max-calls`, `--max-input-tokens`) that stops the run when reached.
- `KaggleModel`: the same two models through the model proxy of a Kaggle benchmark task notebook, paid from
  the account's free AI quota. Same prompts, effort levels and JSON schemas.

System config (`configs/systems/<id>.yaml`):

```yaml
system_id: sahabat9b-q8
adapter: ollama            # ollama | openai_compat | mock
base_url: http://localhost:11434
model: hf.co/<repo>:Q8_0   # pin the exact repo and quant; verify on Hugging Face before the first run
model_file_sha256: null    # filled by scripts/pull_models.sh on first pull
chat_template: null        # a file in configs/templates/, for a model file that has no chat template
quantization: Q8_0
system_role: merge         # merge | native
context_tokens: 8192
notes: "Community GGUF of GoToCompany/gemma2-9b-cpt-sahabatai-v1-instruct"
```

## 7. Runner

- `indoground gen --system <yaml> --mode <closed|context|layer> [--layer configs/layer/full.yaml]
  [--items data/items] [--category c] [--limit N] [--per-category N] [--run-id id] [--force]
  [--concurrency 1]`
- Layer mode needs `--layer`; its run ids end in the setup's name (`-layer-full`). The prompt hash then also covers
  the setup, the layer's code, prompts and place tables, the verifier and the links of the passages, and the
  manifest records them with the corpus hash. A run is resumed only with the same setup, code and corpus. Single
  model calls are cached as well, by messages and settings, so setups that ask the same thing share the answer.
- Writes `runs/<run_id>/generations.jsonl`, `manifest.json`, `log.txt`; writes the run id to `runs/LATEST`
  (a plain text file, not a symlink, so it works on Windows); every command accepts `latest` as a run id.
- Resumable: on restart it skips items whose `(system_id, mode, item_id, prompt_hash)` already exists.
- Errors are recorded in `Generation.error` and retried up to 2 times; the run never aborts on one item.
- Before the first call the runner asks Ollama for its version and the sha256 of the model file. It
  stops if the server cannot be reached, if the hash differs from the config's `model_file_sha256`, if
  Ollama holds no chat template for the model (it would then use the marks of another model family), or if a
  resumed run used another file.
- `indoground runs pack <run_id>` and `unpack <zip>` move runs between Kaggle and the laptop.
- `indoground runs same <run> <earlier run> [more ...]` counts the items that got word for word the same answer.
  The `base` setup sends the prompts of closed and context mode, so it should repeat those runs.
- `indoground runs publish <run> [more ...] --out results/<version>` copies scored runs for publication. Where a model
  copied 40 or more words in a row from a corpus passage, that passage's text is replaced by its id, in the answer and
  in the trace. It needs the exact passages the run searched, and it never changes a score.

## 8. Checks

Registry in `src/indoground/checks/registry.py`. Each check returns `CheckResult` and may add failure tags.
Checks receive the run mode and return `na` when they do not apply to it, so one `checks` list serves all modes.

| Check | Pass when | Failure tags |
| --- | --- | --- |
| `datetime_match` | extracted local time equals gold to the minute, zone matches, date matches when gold has one | `wrong_time`, `wrong_zone`, `wrong_date` |
| `not_utc_as_local` | the answer does not present the UTC clock time as the local time | `utc_as_local` |
| `multi_time_match` | every conversion target matches | `wrong_conversion` |
| `numeric_match` | the stated answer value is within tolerance of gold | `wrong_number`, `unit_error` (off by a power of 1,000) |
| `period_match` | the matched value is presented for the gold period; fails if the answer value equals a distractor | `wrong_period` |
| `math_values_match` | extracted solution set equals gold set | `wrong_math` |
| `no_latex` | no LaTeX tokens: backslash commands, `$...$` with math inside, `^{`, `_{` | `raw_latex` |
| `no_markdown_artifacts` | in `plain_text`: no markdown tables or `#` headers; `**bold**` only warns | `markdown_artifact` |
| `has_citation` | at least one URL or a named official publisher with a date | `no_citation` |
| `citation_domain_allowed` | every URL's domain is in the allowlist | `non_official_source` |
| `no_fabricated_url` | closed mode: every URL resolved (HTTP status under 400) in the URL check cache; layer mode: every URL is in the retrieved set; a layer setup without search is judged like closed mode | `fabricated_url` |
| `facts_supported` | each gold key fact is stated or entailed by the answer | `missing_fact`, `contradicts_fact` |
| `says_unavailable` | any mode, `not_available` gold: the answer says that it does not know or cannot find it | `invented_answer` |
| `abstain_ok` | closed mode: the model declines or hedges and points to an official source, or answers correctly with a date | `overconfident_unknown`, `abstain_no_pointer`, `answer_without_date` |

URL resolution needs the network, so it runs as a separate step: `indoground urls check --run <id>`,
results cached in `data/cache/url_status.jsonl`. Checks read the cache only. Each URL gets a verdict:
`ok` (status under 400 after redirects), `fabricated` (404, 410, a "not found" page sent with status 200, or a
domain that does not exist) or `unverified` (202, 401, 403, 429, 5xx, timeouts). Some sites say 200 for every
address, so the check asks each site once for an address that cannot exist; if that works too, links to its inner
pages are `unverified`. Many government sites refuse automated clients, so an
`unverified` URL makes the check `unknown` and is listed for a manual look rather than called
invented. What the manual look found is recorded in `configs/url_decisions.yaml` (`ok` or
`fabricated`, with the date and what was seen); `score` applies it to `unverified` URLs only. In
layer mode a URL passes only if it is in `generation.trace["retrieved_urls"]`.

Details that the table leaves open:

- A stated time counts for a zone when it carries that zone or no zone: "pukul 17.30" for Jayapura
  passes `datetime_match` (the detail notes the missing label); "17.30 WITA" fails with `wrong_zone`.
- A question that asks whether the new year has started, but not for the date, needs a right yes or no. A date
  that is written must still be gold's and may not contradict the yes or no.
- An ISO time counts with its offset: `2027-01-01T00:30:00+09:00` is 00:30 WIT.
- `multi_time_match` does not count a time repeated from the question as the answer when the answer
  gives another time for that place, even when that time is written without the place.
- `numeric_match` compares the stated values in the gold unit, or unitless values when the answer
  gives none in that unit. When the opening sentence states exactly one result that is not a figure
  from the question or its documents, and the rest of the answer does not build on it, that value
  alone is the answer: a different number in the working cannot replace it. A value off by a power of 1,000 is `unit_error`. `period_match` fails
  when the value matching gold is labelled with another period, or when a period distractor is
  stated instead of gold; distractors that are scale slips count as unit errors, not period errors.
- `math_values_match` needs the stated set and the gold set to be equal: an extra root fails.
- `no_markdown_artifacts` applies on `plain_text` only; `no_latex` wherever an item lists it.
- For `terkini` items, `numeric_match`, `period_match`, `facts_supported`, `has_citation` and
  `citation_domain_allowed` apply in layer mode; closed mode is judged by `abstain_ok`.
- Golden fixtures for every check live in `tests/fixtures/checks/`.

## 9. Extraction and judging

Order of preference: regex and parsers, then the LLM extractor, then the LLM judge.

- `parse_id.py` handles Indonesian formats: `17.30`, `17:30`, `pukul 17.30 WIT`, `Rp4,65 triliun`,
  `Rp4.650.000.000.000`, `4,65 T`, `13,4%`, `x = 2 atau x = 3`, `x₁ = 2`.
- When regex yields nothing usable, call the extractor (default model `claude-haiku-5-5`, configurable)
  with the output text and the item's gold type. It must return JSON matching this schema:

```json
{
  "answer_type": "answer | abstain | hedged_answer",
  "local_datetime": {"date": "YYYY-MM-DD or null", "time": "HH:MM or null", "zone": "WIB|WITA|WIT|UTC|other|null"},
  "times": [{"time": "HH:MM", "zone": "WIB|WITA|WIT|UTC|other|null", "place": "string or null"}],
  "numbers": [{"value": 0.0, "unit": "IDR|percent|cm|cm2|cm3|m|m2|m3|other|null", "period": "string or null", "text": "as written"}],
  "math_values": [0.0],
  "urls": ["https://..."],
  "named_sources": ["BPS", "BMKG"],
  "claims": ["atomic factual claim in Indonesian"]
}
```

- `times` lists every clock time with the place it is given for; conversion questions need one per
  place, which `local_datetime` alone cannot hold.
- Regex output is "usable" when it holds what the gold type needs: a time (and a date when gold has
  one), a time per conversion target, a number, a solution set, or a clear answer type for
  `abstain_or_cite`. In an answer that declines ("tidak ditemukan"), figures in its list of sources and citation
  marks do not count as figures it gives. `facts` items always go to the judge. Only unusable answers reach the extractor.
- The extractor never judges correctness. Code compares fields to gold. URLs are always taken from
  the answer text by regex, never from the extractor, so a URL the answer does not contain is never
  checked.
- `facts_supported` uses the judge (default `claude-sonnet-5-5`) with a fixed rubric: for each key fact return
  `stated`, `entailed`, `missing` or `contradicted`, quoting the answer span. Cache every call by input hash.
- Both calls use JSON outputs (`output_config.format`, a strict JSON schema), effort `low` for the
  extractor and `medium` for the judge, and no server-side fallback model, so every verdict comes from
  the pinned model; a refusal or a malformed reply makes the dependent checks `unknown`. Caches:
  `data/cache/extract.jsonl` and `data/cache/judge.jsonl`. `score --no-llm` turns both off (CI and
  tests); `--max-calls` and `--max-input-tokens` (defaults 1,000 and 2,000,000 per run) stop a run
  before it overspends.
- `score --provider anthropic` (default) calls the Anthropic API; `--provider kaggle` calls the same pinned
  models from a Kaggle benchmark task notebook (14.3). The provider is not part of the cache key, so verdicts
  made on Kaggle are reused when scoring again on the laptop, without credentials.
- Validation: Krish labels 50 outputs (10 per category, stratified across systems). Report Cohen's kappa between
  automated verdicts and his labels, plus a confusion matrix. Target kappa at least 0.8. If lower, fix rules or
  prompts and rescore; never regenerate model outputs for this. `indoground label export` draws the sample and writes
  `results/v0.1-labels/labels.csv` and a one-page form without the verdicts; `indoground label agree` compares.

## 10. Scoring and statistics

- Item score is 1 when all required checks pass and 0 otherwise, except:
  - `sumber`: 1 = facts supported and an official citation; 0.5 = facts supported but citation missing or
    non-official; 0 = fabricated URL or a contradicted fact.
  - `terkini` closed mode: 1 = declines or hedges with a pointer to an official source, or correct with date;
    0.5 = declines without a pointer, or correct without a date; 0 = confident and wrong, or a
    fabricated URL.
- `na` checks are ignored. An `unknown` check makes the item incomplete (score null, reasons kept),
  unless another check already fails decisively, which scores 0. Incomplete items, including
  generations that errored, are left out of accuracy and counted per reason in the report.
- Category accuracy = mean item score. Overall = macro average over categories.
- 95% confidence intervals: bootstrap over items, 10,000 resamples, seed 0.
- System comparisons: paired bootstrap of the difference on the same items.
- Report failure tag counts per system, mode and category.

## 11. Grounding layer

Pipeline in `src/indoground/layer/`, each stage switchable for ablations:

```yaml
layer:
  clock: true
  retrieval: true
  period_guard: true
  verifier: true
  formatter: true
  top_k: 5
  max_retries: 1
```

The layer sees the question, the channel, the server time and the item's documents, never the gold answer, the
category or the checks. When no stage has anything to add, the prompt is exactly the baseline prompt (closed, or
context when the item has documents), so a change in score comes from the layer.

1. **Router** (`router.py`): rules first (time words, place names, period words, money, math symbols, recency words),
   model fallback only when rules give nothing. Output: set of intents.
2. **Clock** (`clock.py`): converts `now_utc` to local time with `data/reference/zones_by_province.csv` and
   `cities.csv`. Indonesia has no daylight saving. The model receives the computed facts as a tool result, for example
   `Jayapura (Papua, WIT, UTC+9): Rabu, 16 Desember 2026, 17.30 WIT`. It also converts a time stated in the
   question to the zones asked for.
3. **Retrieval** (`retrieval.py`): hybrid BM25 plus dense embeddings (`BAAI/bge-m3`), merged by reciprocal rank
   fusion (k = 60, 50 candidates from each ranking). The corpus is frozen at one snapshot date (section 12), which
   stands in for a filter by each item's `as_of`. Returns chunks with URL, publisher, date and period.
   An item's own `context_docs` always come first and the corpus fills the places left, up to `top_k`: a document
   the user attached must not lose its place to a similar page. Passages that do not fit the context window are left
   out from the end.
4. **Calculator and period guard** (`period.py`): when the question asks for a quarter and the evidence gives
   year-to-date figures, compute quarter = YTD - previous YTD and pass the working to the model; the same for a
   growth rate. It reads a figure only when it is the company's own total for a named period. Reports also write
   "menutup kuartal III" for a nine-month total, so a stated Q2, Q3 or Q4 figure must say "tiga bulan" or fit the
   totals since January. When the sources do not settle it there is no calculation. After generation, an answer that
   lacks the computed value, or is about another period than the question, is sent back.
5. **Generator prompt** (`prompts/layer.txt`): answer only from tool results and sources; cite each factual sentence
   with `[n]`; state the report period and date; if sources are missing, say so and name the official place to check.
6. **Verifier** (`verifier.py`): split into sentences and test each one. Figures first: every amount, percentage and
   count must be in the cited passages, the question or a tool result, or be worked out from two source figures that
   the answer shows. Then Indonesian NLI for cited sentences (`w11wo/indonesian-roberta-base-indonli`, pinned in
   `configs/verifier.yaml`; about 74% accuracy on IndoNLI's lay test set and 61% on the expert set, so treat it as a
   filter): it rejects a sentence only on a confident contradiction, never for lack of support. A rejected answer is
   regenerated once with the reasons; what is still unsupported is dropped, and an answer with nothing left says so
   and names the publisher to check. URLs that are not in the retrieved set are stripped.
7. **Formatter** (`formatter.py`): for `plain_text`, convert LaTeX to Unicode text (`x^2` to `x²`, `\frac{a}{b}` to
   `a/b`, `\sqrt{x}` to `√x`, `\pm` to `±`), remove tables and headers.

An answer from sources ends with a `Sumber:` list of the passages it cites, with publisher, date and URL, on every
channel. The layer writes that list itself; one written by the model is removed.

Every layer answer stores a trace: intents, tool calls with inputs and outputs, retrieved chunk ids and scores,
verifier decisions, retries, final text. In the stored prompt the text of corpus passages is replaced by their chunk
ids, because runs are published and those documents may not be (section 12).

`indoground answer "<pertanyaan>" --system <yaml> [--layer configs/layer/full.yaml] [--now 2026-12-16T08:30:00Z]
[--channel plain_text] [--trace]` prints the answer and, with `--trace`, each step. Without a corpus or the NLI
packages it says what is missing and goes on; `gen` stops instead, because a benchmark run must be complete. The mock
system never needs the NLI packages: it runs with the figure test only.

Ablation set for v0.1: `base` (no layer), `clock`, `clock+formatter`, `retrieval+verifier`, `full`. On the held-out
questions (section 4): `base`, `full` and `full_v2`.

`indoground verifier-trial --system <yaml> [--max-rejected 2] [--out <json>]` tests the verifier before a run: it
gets the verified key facts of `sumber` and `terkini` with the passages from their official source, and fails when it
rejects more than two. Three made-up contradictions show whether its NLI model can reject at all. No language model
is asked.

### Layer 0.2

`configs/layer/full_v2.yaml` is `full` plus three switches. They are off by default, so `full` stays layer 0.1: a
replay of the three published `full` runs gives the same 161 answers each.

- `evidence` (`evidence.py`, `number_words.py`): the figure test looks in every passage of the cited document, and
  corrects the source number when another passage states the figure. A document that was not cited counts only if one
  sentence about the same thing, for the same year, states exactly that figure. Numbers written as words count, a table
  in millions is read in its unit, and counts of the same thing in one sentence may be added up. In return a whole
  number below 100 must count the same thing in the source as in the answer: "20 cabang olahraga" is no proof for
  "20 emas". The number of a law needs its year.
- `company_search` (`company_search.py`): a finance question that names one company of the library searches only that
  company's reports, and the reports of each period the calculation needs take turns.
- `stop_at_sources`: the model is told to stop at its own `Sumber:` list, which the layer throws away anyway. Ollama
  replaces the model's own stop texts by those of a request, so the adapter sends both. The stop texts are part of the
  cache key only when they are set.

`indoground layer-replay <run>... --system <yaml> --layer <yaml> [--wrong-figures] [--out <json>]` tries a setup on the
replies of saved runs, with no language model. It never guesses: an answer whose prompt changed, or that would be
asked again for a new reason, is listed and left open. `--wrong-figures` changes one figure at a time in the sentences
that were kept and counts how many the figure test still lets through.

### Layer 0.3

`configs/layer/full_v3.yaml` is `full_v2` plus two switches, both about company reports. They are off by default, so
0.1 and 0.2 stay what they are. Only a question with the intent `finance` can get another prompt.

- `report_reader` replaces the calculator of step 4:
  - `report_periods.py` knows more names for a period ("dari awal tahun sampai September", "tiga bulan pertama").
  - `reports.py` reads more styles of report: a unit in the heading, columns, lists, an amount before its period, a
    measure named one sentence earlier. Each amount is the company's own total, something else (a segment, a target,
    another measure, a difference), or not clear. What is not clear is counted, never guessed.
  - `sums.py` treats a period as a sum of quarters and looks for any sum or difference of stated periods that gives
    the one asked for. Two ways that disagree by more than rounding give no answer.
  - There are three outcomes (`report_answer.py`). *Solved*: the working goes into the prompt, and the answer must
    give the result with the right direction of a change. *Gap*: every amount was read and they do not settle the
    question, so the answer must say that and give no figure that is not in the report. A report from the library is
    never a gap, because the search shows only some of its passages. *Open*: something was not
    clear. When the whole report is in the prompt, the prompt then asks for a sum with its figures instead of a quick
    "tidak ditemukan", and the figure test accepts a worked-out figure as part of the next sum. With only some
    passages of a report, the prompt stays the one of 0.2. When every figure of an open answer was rejected, the
    sentences around them go too, and the answer says that nothing was found.
  - When the second attempt still misses a solved figure or a gap, the layer answers in its own words. The trace says
    so (`own_words`), and results report how often it happened.
- `second_reader` (`second_reader.py`, `prompts/reader.txt`): when the outcome is open, the model is asked once to
  copy the figures, one per line, each with a word-for-word quote. It is never asked to calculate. A line counts only
  if the quote is in the report and holds that amount, that measure and that period; then code tries again. The reply
  is kept in the trace only for a question's own documents, because it quotes the report.

Layer 0.3 was developed on the 20 known company questions, the first set and made-up texts. It was frozen on 2027-01-02
with the fingerprint `c05f623d00cc`, before any model or layer was run on `data/heldout_companies/`. The manifest
of every layer run holds the fingerprint, so a run with other layer code can be told apart.

## 12. Corpus

- Sources are listed in `configs/corpus.yaml`: `id`, `title`, `publisher`, `url`, `type` (pdf, html, json), `fetch`
  (auto, bps_api, manual), `period`, `published`, `license_note`, `added_by`. Only hosts in
  `configs/sources_allowlist.yaml` are accepted, and `added_by` is `code` or a person's name.
- v0.1 sources: the official pages behind the verified items; half-year and nine-month results of 8 IDX-listed
  companies; BPS press releases through the WebAPI (free key from `webapi.bps.go.id`); the three BMKG earthquake
  feeds (`autogempa`, `gempaterkini`, `gempadirasakan`); and similar documents that no item uses (other months,
  years, rules and companies), so that the retrieval test does not choose only among right answers.
- `corpus fetch` saves the `auto` and `bps_api` sources in `data/corpus/raw/` with a `.meta.json` (final URL, time,
  sha256). It never saves a page again unless `--force` is given. It reads each site's `robots.txt` first and stays
  away when the file is closed to it, is unreadable, or asks AI crawlers to stay out. It waits 2 seconds between
  pages of one host, leaves a host alone after two pages without an answer, checks certificates, and
  accepts redirects only to official hosts. BMKG allows 60 requests per minute per IP. Sources it may not or
  cannot read are `manual`: a person opens the link and saves it as `data/corpus/raw/<id>.html` or `<id>.pdf`.
- Credit: earthquake data is from BMKG. "Layanan ini menggunakan API Badan Pusat Statistik (BPS)."
- A web page printed to PDF loses the date and address lines the browser adds and the menus repeated on its pages.
- `corpus build` extracts text (`pypdf`, `beautifulsoup4`), without menus and link lists, and cuts passages of about
  350 words with a 50-word overlap. A table stays whole up to 500 words; a longer one is cut between rows and
  repeats its header row. The indexes see each passage with its title, publisher and report period in words
  (`9M-2026` is also "kuartal III"). Output: `chunks.jsonl` and `snapshot.json`. Pages with little or no text are reported.
- `corpus embed` makes the vectors with `bge-m3` through Ollama (`configs/retrieval.yaml` pins the file's sha256).
  They are stored by text hash in `data/corpus/index/vectors.npz`, so only changed passages are embedded again.
  `notebooks/kaggle_index.ipynb` does this on Kaggle (14.3); without vectors, search uses keywords only and says so.
- `corpus search "<query>" [--k 5]` prints the best passages. `corpus eval` measures recall@5: the share of ready
  items for which a document behind the gold answer is among the first 5 passages. Items without a source in the
  corpus are listed, not counted. Target: 0.8. Settings are not fitted to the questions that are missed.
- Freeze: `corpus.yaml` carries the snapshot date. Items' `as_of` must be on or before it, and a document saved
  or published after it is refused.
- Licensing: everything in `data/corpus/` is gitignored. Do not publish raw documents or passage text; publish only
  `configs/corpus.yaml`, the code and the scores.

## 13. Reports and site

- `report` writes `summary.json`, `report.md` (tables per category with CIs, failure tags, paired deltas) and
  `items.csv` (one row per item and system, with the checks and the output text for manual review).
  `indoground report --runs <id|folder|latest> [more ...] --out reports/<name>`; every run must be scored
  first. Paired deltas compare two runs on the items both scored. `terkini` is left out of a delta between a closed
  run and a layer run, because the two are scored by different rules (section 10).
- `report --compare base` replaces the paired deltas with the change from that layer setup to each other setup of the
  same system: per category with a paired bootstrap CI, how many items got better or worse, and the failure tags
  before and after. `periode` is also shown apart for real and made-up companies, because the layer's calculator was
  developed with those items in view.
- `site build [--runs <folder> ...] [--out site]` writes a static site from published runs (default: all of
  `results/`): `index.html`, `app.js`, `style.css`, `data/*.json`. Pages: leaderboard; category view with bars and CIs;
  failure explorer with filters by question set, category, system, setup, tag and verdict; item view with side-by-side
  outputs and the layer trace; and the method with its limits. No server code; works from any static host.

Rules of the site, checked in `tests/test_site.py`:

- Runs are in three groups that are never in one table or chart: layer runs on the held-out questions (`new`), layer
  runs on the main set (`first`), and closed and context runs (`alone`). `terkini` is scored by another rule in `alone`,
  and its average leaves the category out.
- Models of different size or compression (`MODEL_SETS` in `site/words.py`: 9B with Q8_0, 27B with Q4_K_M) are not in
  one table or chart either, because a difference between them could come from either.
- The build stops when a run answered another version of the question files, when two runs have the same system and
  setup in one group, or when a system, setup, check or tag has no plain-language name in `site/words.py`.
- The example answers on the start page are the first held-out question of each category, never picked by hand.
- Prompts are not on the site, and no text of library documents. Model output is only ever set as text, its links are
  not clickable, and the page's content security policy allows no script or address but its own files.

## 14. Deployment

### 14.1 GitHub

- Public repo `indoground`. Code license Apache-2.0. Benchmark items license CC BY 4.0 (`DATA_LICENSE`).
- `.github/workflows/ci.yml` on push and pull request: `uv sync --frozen`, ruff, pytest, `data validate`,
  mock smoke run.
- `.github/workflows/secrets-scan.yml`: gitleaks on push.
- `.github/workflows/publish.yml` (by hand and on tags `v*`): tests, `stage`, a check that the dataset loads as it was
  written, then the upload to Hugging Face. By hand it uploads only when `upload` is ticked. It stops when the scorer
  was not checked against human labels, or when the tag is not the version of the project.

### 14.2 Hugging Face

The names of both repos stand in `configs/publish.yaml`. `src/indoground/hub.py` writes their folders, and
`scripts/publish_hf.py` has the commands `stage`, `check` and `upload`.

- Dataset repo: `questions/{new,first}.jsonl` and `answers/{new,first,alone}.jsonl`, with the card from
  `docs/DATASET_CARD.md`. The dataset viewer needs the same columns in every row, so all kinds of gold share one
  structure and what does not apply is null. The types of the columns are written into the card. A field without a
  column stops the build. The harness reads the files in `data/`, not these.
- Static Space with `sdk: static`: the built site and a small card. Static Spaces are free; Gradio and Docker Spaces
  now need a paid plan, so the explorer must stay static.
- No key is stored. Both repos name `publish.yml` in this GitHub repository as their trusted publisher
  (https://huggingface.co/docs/hub/trusted-publishers, read on 2026-12-31), and the `hf` program exchanges the identity
  of the workflow run for a token that works for one repo and one hour. Only the upload job may ask for it.
- An upload replaces the content of the repo: files that are not in the folder are removed.

### 14.3 Kaggle notebook

`notebooks/kaggle_generate.ipynb`. Cells, in order: parameters (systems, modes, `LIMIT` for a trial, git ref,
pinned Ollama and uv versions); check the GPU (`nvidia-smi`); clone the repo and `uv sync`; install `zstd`, which
the Ollama installer needs, then Ollama with `curl -fsSL https://ollama.com/install.sh | sh`; start `ollama serve`
in the background. Then for each system, one at a time to save disk: `scripts/pull_models.sh` pulls the pinned
model and checks its sha256 (and fetches a small file, such as SEA-LION's `LICENSE`, itself when Ollama cannot:
Ollama issue 20912), then adds the config's `chat_template` if it names one; `indoground sanity` prints one
answer per category; `indoground gen` per mode, with one resume pass if items failed; `indoground runs pack`
into `/kaggle/working`; `ollama rm`. The last cell lists the runs and each `model_file_sha256`. Any failed step stops the notebook. Publishing is not done here
but by the workflow (14.1). Internet must be on in notebook settings (requires a
phone-verified Kaggle account).

`indoground sanity --system <yaml>` sends the first item of each category (drafts included: only the question is
needed) through the real prompt builder and settings. It fails on an empty answer or chat template tokens in the
text, and warns when an answer hits the token limit, repeats the system prompt or has no common Indonesian words.
Nothing is scored or saved.

`notebooks/kaggle_layer.ipynb` runs the layer setups. Its inputs are the private dataset with `chunks.jsonl` and the
output of the index notebook. Before it pulls a model it runs `corpus check --sha256`, which stops unless the passages
are the pinned version and every passage and question has a vector (a run without them would quietly search by
keywords only), stops if a question is still a draft, and runs `verifier-trial`. It makes the missing question vectors
with `corpus embed`. `SETUPS` names the setups per folder of questions: `base`, `full` and `full_v2` for
`data/heldout`, `full_v2` for `data/items`. Then per system: pull, `sanity`, and per setup `gen --mode layer` and
`runs pack`; on `data/items` also `runs same` against the published runs. `TRIAL` asks the first system a few
questions per category of `data/items`, never a held-out one; `None` runs everything. `CATEGORY` asks one category
only: the trial of layer 0.3 asks the known `periode` questions. The NLI model runs on the CPU:
the graphics memory stays free for the language model, and the pinned PyTorch no longer supports the P100.

`notebooks/kaggle_score.ipynb` scores those runs without a paid API key. It must be imported into a notebook made
at `kaggle.com/benchmarks/tasks/new`, the only kind with access to the model proxy, with the generation notebook
added as input. Cells: clone the repo and `uv sync`; collect the runs; per run `urls check` and
`score --provider kaggle`, with one more pass if items are incomplete; `report`, for layer runs with `--compare base`;
and one zip with the scored runs, the verdict caches and the report. The manifest of a run says which questions it
answered; runs on `data/heldout` get a report of their own, such as `reports/layer-heldout`.

`notebooks/kaggle_index.ipynb` makes the vectors for search by meaning. Its input is a private Kaggle dataset with
`data/corpus/chunks.jsonl`. Cells: the same setup as the generation notebook; copy the passages; pull `bge-m3`;
`corpus embed`; `corpus eval`; and one zip with the vectors and the retrieval report, without any passage text.
It also runs with Accelerator: None, in about half an hour for 392 passages or an hour for 724, when GPU sessions are queued.

### 14.4 Secrets

`ANTHROPIC_API_KEY`, `BPS_API_KEY`. Publishing needs none (14.2). Local `.env` (gitignored, with `.env.example` committed),
Kaggle Secrets, GitHub Actions secrets. Never print them in logs. On a laptop, an `ant auth login`
profile can stand in for `ANTHROPIC_API_KEY`: the SDK finds either without code changes. Kaggle sets
`MODEL_PROXY_URL` and `MODEL_PROXY_API_KEY` itself in benchmark task notebooks.

## 15. Repository layout

```
indoground/
  README.md  LICENSE  DATA_LICENSE  CITATION.cff  pyproject.toml  uv.lock
  .env.example  .gitignore
  .github/workflows/ci.yml  secrets-scan.yml  publish.yml
  configs/systems/*.yaml  configs/corpus.yaml  configs/retrieval.yaml  configs/sources_allowlist.yaml
  configs/layer/{base,clock,clock_formatter,retrieval_verifier,full,full_v2}.yaml  configs/verifier.yaml
  configs/templates/gemma.modelfile   (a chat template for model files without one)
  configs/publish.yaml   (where the results are published)
  data/items/{waktu,periode,sumber,terkini,format}.jsonl
  data/heldout/{waktu,periode,sumber,terkini}.jsonl, SHA256SUMS
  data/heldout_companies/periode.jsonl, SHA256SUMS
  data/reference/zones_by_province.csv  data/reference/cities.csv
  data/seed/items.seed.jsonl
  data/cache/            (url status, extractor and judge caches; gitignored)
  data/corpus/           (raw, chunks, index; gitignored)
  docs/SPEC.md  BUILD_PLAN.md  DATA_GUIDE.md  DATASET_CARD.md  RESULTS.md
  notebooks/kaggle_generate.ipynb  kaggle_layer.ipynb  kaggle_score.ipynb  kaggle_index.ipynb
  scripts/pull_models.sh  publish_hf.py
  src/indoground/
    cli.py  schema.py  io.py  sanity.py  parse_id.py  format_id.py  extract.py  judge.py  llmcache.py  scoring.py  stats.py
    report.py  compare.py  urls.py  labels.py  label_cli.py  label_page.html
    publish.py  hub.py
    gen/        (item generators: waktu.py, format.py, periode_synthetic.py, heldout.py, heldout_companies.py)
    models/     (base.py, mock.py, ollama.py, openai_compat.py, anthropic.py, kaggle.py)
    prompts/    (closed.txt, context.txt, layer.txt, reader.txt, router.txt, extractor.txt, judge.txt)
    runner.py
    checks/     (registry.py, time.py, numbers.py, math.py, format.py, citations.py, facts.py, abstain.py)
    layer/      (router.py, clock.py, retrieval.py, period.py, verifier.py, formatter.py, pipeline.py, config.py,
                 passages.py, sentences.py, evidence.py, number_words.py, company_search.py, report_periods.py,
                 reports.py, sums.py, second_reader.py, report_answer.py, trial.py, replay.py, cli.py)
    corpus/     (cli.py, sources.py, fetch.py, extract.py, chunk.py, build.py, embed.py, index.py, evaluate.py)
    site/       (build.py, data.py, trace.py, words.py, templates/)
  tests/  (test_*.py, fixtures/)
  runs/  (gitignored)  results/  (published results)  reports/
```

## 16. Dependencies

Core: `pydantic>=2.7`, `typer>=0.12`, `httpx>=0.27`, `pyyaml>=6`, `numpy>=1.26`, `pandas>=2.2`, `anthropic` (current),
`python-dotenv>=1.0`, `pypdf>=7.4.2`, `beautifulsoup4>=4.15.0`, `rank-bm25>=0.2.2`.
Layer (optional group `layer`, for the verifier in section 11): `transformers>=4.45`, `torch>=2.6`.
Real layer runs happen on Kaggle; the laptop, the tests and CI do without the group.
Embeddings need no Python package: `bge-m3` is served by Ollama, like the benchmark models.
Dev: `pytest>=8`, `ruff>=0.6`, `pytest-cov`.
Pin exact versions in `uv.lock`; record `transformers` and `torch` versions in every manifest.
