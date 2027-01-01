"""Default repository paths, resolved from the package location so commands work from any folder."""

from __future__ import annotations

from pathlib import Path


def _find_repo_root() -> Path:
    # src/indoground/paths.py -> repo root is two levels above the package.
    candidate = Path(__file__).resolve().parents[2]
    if (candidate / "pyproject.toml").is_file():
        return candidate
    return Path.cwd()


REPO_ROOT = _find_repo_root()
DATA_DIR = REPO_ROOT / "data"
ITEMS_DIR = DATA_DIR / "items"
HELDOUT_DIR = DATA_DIR / "heldout"
COMPANIES_DIR = DATA_DIR / "heldout_companies"  # the second held-out set, for layer 0.3
SEED_FILE = DATA_DIR / "seed" / "items.seed.jsonl"
REFERENCE_DIR = DATA_DIR / "reference"
CONFIGS_DIR = REPO_ROOT / "configs"
ALLOWLIST_FILE = CONFIGS_DIR / "sources_allowlist.yaml"
URL_DECISIONS_FILE = CONFIGS_DIR / "url_decisions.yaml"
SYSTEMS_DIR = CONFIGS_DIR / "systems"
RUNS_DIR = REPO_ROOT / "runs"
CACHE_DIR = DATA_DIR / "cache"
GENERATION_CACHE_DIR = CACHE_DIR / "generations"
EXTRACT_CACHE_FILE = CACHE_DIR / "extract.jsonl"
JUDGE_CACHE_FILE = CACHE_DIR / "judge.jsonl"
URL_STATUS_FILE = CACHE_DIR / "url_status.jsonl"
CORPUS_FILE = CONFIGS_DIR / "corpus.yaml"
RETRIEVAL_FILE = CONFIGS_DIR / "retrieval.yaml"
LAYERS_DIR = CONFIGS_DIR / "layer"
VERIFIER_FILE = CONFIGS_DIR / "verifier.yaml"
CORPUS_DIR = DATA_DIR / "corpus"
REPORTS_DIR = REPO_ROOT / "reports"
RESULTS_DIR = REPO_ROOT / "results"
SITE_DIR = REPO_ROOT / "site"
PUBLISH_FILE = CONFIGS_DIR / "publish.yaml"
ENV_FILE = REPO_ROOT / ".env"
