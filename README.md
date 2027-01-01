# IndoGround

Indonesian AI assistants get simple things wrong: the time in Makassar, one quarter's revenue, a link to the official
source. IndoGround measures this with 231 verified questions, and tests whether a layer of ordinary code around an open
model repairs it without retraining. The first target is Sahabat-AI 9B, tested as an open-weight model.

**[See the results and read every answer](https://huggingface.co/spaces/LuminoSage6336/indoground-explorer)** ·
[Dataset](https://huggingface.co/datasets/LuminoSage6336/indoground) · [Full results and limits](docs/RESULTS.md)

## The problem

In November 2026 [Bisnis.com wrote about the Sahabat-AI app](https://teknologi.bisnis.com/read/20261120/101/2023062/jajal-sahabat-ai-buatan-indosat-pengguna-ai-lokal-butuh-ditingkatkan).
It praises the regional languages, the local knowledge and the speed, and describes these problems:

| Reported | By | Tested here as |
| --- | --- | --- |
| Times and dates given in UTC | Google Play reviews | `waktu`: local time in WIB, WITA and WIT |
| Formulas shown as raw code | Google Play reviews, and Bisnis.com's own small test | `format`: plain text for a chat app |
| A nine-month figure for a question about one quarter | Bisnis.com's test | `periode`: quarter or year to date |
| No official link, although the question asked for one | Bisnis.com's test | `sumber`: a fact with an official source |
| A recent event described without source or date | Bisnis.com's test | `terkini`: recent facts, and saying "I don't know" |

IndoGround does not test that app, which may use another model and its own tools. It tests the open 9B model of the same
name, and two related models: Gemma 2 9B, on which it was built, and SEA-LION v3 9B. GoTo's newer 27B model was added in
January 2027.

## Results

70 new questions that the layer was never tuned on. Each cell: no layer → layer 0.1 → layer 0.2.

| Category | Questions | Sahabat-AI 9B | Gemma 2 9B | SEA-LION v3 9B |
| --- | ---: | ---: | ---: | ---: |
| waktu | 20 | 15.0% → 75.0% → 75.0% | 10.0% → 75.0% → 75.0% | 15.0% → 75.0% → 75.0% |
| periode | 20 | 45.0% → 35.0% → 35.0% | 45.0% → 35.0% → 35.0% | 50.0% → 35.0% → 35.0% |
| sumber | 7 | 0.0% → 100.0% → 100.0% | 0.0% → 100.0% → 100.0% | 0.0% → 85.7% → 100.0% |
| terkini | 23 | 60.9% → 91.3% → 95.7% | 60.9% → 91.3% → 95.7% | 52.2% → 91.3% → 95.7% |
| Average of the four | 70 | 30.2% → 75.3% → 76.4% | 29.0% → 75.3% → 76.4% | 29.3% → 71.8% → 76.4% |

- The layer clearly helps with local time, official sources and recent facts, for all models.
- **It does not help with company figures per quarter.** On the 161 questions that were in view while the layer was built,
  that category went to 100%. On new ones its calculator could not read most of the reports.
- `format` is not in this table. On the first questions these models already wrote plain text, so the app's problem with
  formulas does not show in them.
- An automatic scorer gave the scores on this page. It agreed with a person on 48 of 49 answers (Cohen's kappa 0.96).

### GoTo's 27B model

GoTo-AI-Gemma-3-27B-IT next to Gemma 3 27B, on which it was built. The same 70 questions, no layer → layer 0.2.

| Category | Questions | GoTo-AI 27B | Gemma 3 27B |
| --- | ---: | ---: | ---: |
| waktu | 20 | 25.0% → 85.0% | 30.0% → 80.0% |
| periode | 20 | 70.0% → 40.0% | 60.0% → 40.0% |
| sumber | 7 | 0.0% → 100.0% | 0.0% → 100.0% |
| terkini | 23 | 39.1% → 91.3% | 39.1% → 95.7% |
| Average of the four | 70 | 33.5% → 79.1% | 32.3% → 78.9% |

- The two models are level: with the layer, each answers 53 of 70 questions right, from 28 and 27 without it.
- **For both, the layer clearly makes company figures per quarter worse.** These models can already do part of the sums, and
  the layer makes them say "not found" instead.
- Do not compare them with the 9B models: they are larger, but compressed more (Q4_K_M, not Q8_0).
  [More on this test](docs/RESULTS.md#gotos-27b-model).

## How the layer works

```
question → router → clock              UTC to WIB, WITA or WIT
                  → search             114 official documents, by words and by meaning
                  → period calculator  a quarter from the totals that companies report
         → model
         → checker    every figure and link must be in the sources; if not: one retry, then removed
         → formatter  formula code to plain signs
         → answer with links
```

Code does the lookups and the arithmetic, and the model writes the sentence. When the sources do not hold the answer, the
layer makes the model say so. Every step is saved, and the results site shows them for each answer. Details:
[`docs/SPEC.md`](docs/SPEC.md), section 11.

## Try it

You need [uv](https://docs.astral.sh/uv/), which installs Python 3.11 itself. This runs without a GPU, a model or a key:

```bash
uv sync
uv run indoground answer "Jam berapa sekarang di Jayapura?" --system configs/systems/mock.yaml --layer configs/layer/clock.yaml --trace
uv run indoground site build
uv run python -m http.server --directory site   # the results site, at http://localhost:8000
```

## Test another model

A model is one YAML file in [`configs/systems/`](configs/systems). Two ways to serve it:

- **Ollama**, for a GGUF file that fits on one GPU: copy
  [`sahabat9b_q8.yaml`](configs/systems/sahabat9b_q8.yaml) and change the model name.
  If Ollama has no chat template for it, the run stops and says what to add.
- **Any OpenAI-compatible server**, such as vLLM or llama.cpp: copy
  [`sahabat70b_vllm.yaml`](configs/systems/sahabat70b_vllm.yaml).

That second file is for the 70B model of Sahabat-AI. **It has not been tested:** the model needs about 140 GB of GPU memory.
The file holds the pinned version and the vLLM command.

Then ask the new questions and score the answers:

```bash
uv run indoground sanity --system configs/systems/my_model.yaml     # one answer per category, to look at
uv run indoground gen --system configs/systems/my_model.yaml --mode layer --layer configs/layer/base.yaml --items data/heldout
uv run indoground urls check --run latest                           # do the links in the answers work?
uv run indoground score --run latest --items data/heldout           # --no-llm: without an API key, facts stay unscored
uv run indoground report --runs latest --items data/heldout --out reports/my-model
```

`base.yaml` is the "no layer" of the table. `clock.yaml` works right away. The setups with search (`full.yaml`,
`full_v2.yaml`) need the document library, which may not be republished; you build it from the list of links:

```bash
uv sync --extra layer              # the model of the checker
uv run indoground corpus fetch     # also lists the documents to save by hand
uv run indoground corpus build
uv run indoground corpus embed     # needs Ollama
```

The published runs were made on free Kaggle GPUs with the notebooks in [`notebooks/`](notebooks).

## Limits

- The question sets are small, so a difference of a few points means little. The intervals are in
  [`docs/RESULTS.md`](docs/RESULTS.md).
- Each model was run from one compressed file (Q8_0 for the 9B models, Q4_K_M for 27B), with one answer per question.
- The library holds the documents that answer the questions. What the layer does when one is missing was not measured.
- Indonesian only. Regional languages, tone and speed were not measured.
- One person checked the facts and labelled the answers.
- The 70 new questions are public now. A later version of the layer needs others.

## In this repository

| Path | Contents |
| --- | --- |
| `data/items/`, `data/heldout/` | The first 161 questions and the 70 new ones, one JSONL file per category |
| `data/heldout_companies/` | 40 questions about made-up company reports, locked for the next version of the layer. No model has answered them yet |
| `results/`, `reports/` | Every published answer and score, and the tables made from them |
| `src/indoground/` | Test harness, checks, scoring, the layer, the document tools, the site builder |
| `configs/` | Models, layer setups, document list, allowed sources |
| `notebooks/` | The Kaggle notebooks of the runs |
| `docs/` | [Results](docs/RESULTS.md), [specification](docs/SPEC.md), [build plan](docs/BUILD_PLAN.md), [how questions are written](docs/DATA_GUIDE.md), [dataset card](docs/DATASET_CARD.md) |

Checks for a change: `uv run pytest -q`, then `uv run ruff check . && uv run ruff format --check .`. API keys go in
`.env` (see `.env.example`), never in the repository.

## Citation

```bibtex
@misc{indoground2026,
  title  = {IndoGround: an open benchmark and grounding layer for Indonesian LLM assistants},
  author = {Jain, Krish},
  year   = {2026},
  note   = {Version 0.1.0},
  url    = {https://github.com/LuminoSage/indoground}
}
```

## Sources and licence

Every document is listed with its publisher and link in [`configs/corpus.yaml`](configs/corpus.yaml).
Earthquake data: BMKG (Badan Meteorologi, Klimatologi, dan Geofisika).
Layanan ini menggunakan API Badan Pusat Statistik (BPS).

Code: Apache-2.0 ([`LICENSE`](LICENSE)). Questions and results: CC BY 4.0 ([`DATA_LICENSE`](DATA_LICENSE)). The models have
their own terms. IndoGround is not connected to GoTo, Indosat, Google or AI Singapore.
