# IndoGround

An open benchmark and a grounding layer for Indonesian LLM assistants.

IndoGround measures five failures that users report in Indonesian AI assistants (local time across WIB, WITA
and WIT; quarter versus year-to-date figures; official sources; recent facts; plain-text formatting) and tests
whether a thin engineering layer fixes them without retraining the model. The first target is Sahabat-AI 9B,
tested as an open-weight model.

> Status: v0.1 in development. First results are in [`docs/RESULTS.md`](docs/RESULTS.md). They are provisional until
> the automatic scorer has been checked against human labels.

## Setup

Requires [uv](https://docs.astral.sh/uv/). uv installs Python 3.11 on first sync.

```bash
uv sync
uv run indoground --help
```

## Development

```bash
uv run pytest -q
uv run ruff check . && uv run ruff format --check .
```

The search corpus is built locally from official pages; its text is not in the repo:

```bash
uv run indoground corpus fetch    # lists the documents that have to be saved by hand
uv run indoground corpus build
uv run indoground corpus search "inflasi November 2026"
uv run indoground corpus eval
```

Real model runs happen on Kaggle GPUs; the laptop runs tests and a mock model. API keys go in `.env`
(see `.env.example`), never in the repo.

## Layout

| Path | Contents |
| --- | --- |
| `src/indoground/` | Harness, checks, scoring, reports, grounding layer, corpus tools, site builder |
| `data/items/` | Benchmark items, one JSONL file per category |
| `data/reference/` | Province and city time-zone tables |
| `data/seed/` | Seed items |
| `configs/` | System configs, corpus sources, source allowlist |
| `results/` | Published answers and scores of the model runs |
| `reports/` | Tables made from the results |
| `docs/` | Results, specification, build plan, data guide |

## Documentation

- [`docs/RESULTS.md`](docs/RESULTS.md): the v0.1 results and their limits
- [`docs/SPEC.md`](docs/SPEC.md): schemas, checks, scoring, the layer, deployment
- [`docs/BUILD_PLAN.md`](docs/BUILD_PLAN.md): build phases and acceptance checks
- [`docs/DATA_GUIDE.md`](docs/DATA_GUIDE.md): how items are written and verified

## Data sources

Every document is listed with its publisher and link in [`configs/corpus.yaml`](configs/corpus.yaml).
Earthquake data: BMKG (Badan Meteorologi, Klimatologi, dan Geofisika).
Layanan ini menggunakan API Badan Pusat Statistik (BPS).

## License

Code: Apache-2.0 ([`LICENSE`](LICENSE)). Benchmark data and results: CC BY 4.0 ([`DATA_LICENSE`](DATA_LICENSE)).
