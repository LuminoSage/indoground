# IndoGround starter kit

IndoGround is an open Indonesian benchmark plus a grounding layer for LLM assistants. Project 1 targets
Sahabat-AI 9B. This kit holds the specification, build plan, data guide and seed data the project is built from.

## What is in the kit

| Path | Purpose |
| --- | --- |
| `docs/SPEC.md` | Technical contract: schemas, checks, scoring, the layer, deployment |
| `docs/BUILD_PLAN.md` | Phases 0 to 10, each with acceptance checks and manual steps |
| `docs/DATA_GUIDE.md` | How benchmark items are written and verified |
| `data/reference/` | Province and city time-zone tables (38 provinces) |
| `data/seed/items.seed.jsonl` | 11 ready seed items with computed gold, plus 2 drafts to complete from official sources |
| `configs/` | Source allowlist and model configs to verify before the first Kaggle run |

## Start

1. Install: Python 3.11, [uv](https://docs.astral.sh/uv/), Git, [Ollama](https://ollama.com).
2. Work through `docs/BUILD_PLAN.md` one phase at a time, starting with phase 0.
3. For each phase: plan the work, build it with tests, run the acceptance checks, review the diff, then commit
   as `phase N: <summary>`.
4. Start writing the official-source items during phase 1.

## Rules that protect the benchmark

- Factual gold answers and source URLs are never generated. Each one is verified by hand from official documents.
- Real model runs happen on Kaggle GPUs. The laptop runs tests and the mock model.
- Secrets live in `.env`, Kaggle Secrets and GitHub Actions secrets, never in the repo.
