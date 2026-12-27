"""System configs in configs/systems/ load and are pinned."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from indoground.config import SystemConfig, load_system_config
from indoground.paths import SYSTEMS_DIR

CONFIGS = sorted(SYSTEMS_DIR.glob("*.yaml"))
BENCHMARK_SYSTEMS = {"sahabat9b-q8", "gemma2-9b-q8", "sealion3-9b-q8"}


@pytest.mark.parametrize("path", CONFIGS, ids=lambda p: p.name)
def test_config_loads_and_is_pinned(path: Path) -> None:
    config = load_system_config(path)
    assert config.model.upper() != "TODO"
    assert path.stem.replace("_", "-").startswith(config.system_id.split("-")[0])


def test_expected_systems_exist() -> None:
    ids = {load_system_config(path).system_id for path in CONFIGS}
    assert BENCHMARK_SYSTEMS | {"mock", "local-tiny"} <= ids


def test_benchmark_systems_share_settings() -> None:
    for path in CONFIGS:
        config = load_system_config(path)
        if config.system_id not in BENCHMARK_SYSTEMS:
            continue
        assert config.adapter == "ollama"
        assert config.quantization == "Q8_0"
        assert config.context_tokens == 8192
        assert config.system_role == "merge"  # Gemma 2 chat templates have no system role
        # Empty until the first pull; then it must be the upstream hash noted in the comments.
        upstream = re.search(r"# .*sha256\s+([0-9a-f]{64})", path.read_text(encoding="utf-8"))
        assert upstream, f"{path.name} does not note the upstream sha256"
        assert config.model_file_sha256 in (None, upstream[1])


@pytest.mark.parametrize(
    ("fields", "match"),
    [
        ({"adapter": "ollama", "model": "TODO", "base_url": "http://h"}, "TODO"),
        ({"adapter": "ollama", "model": "m"}, "base_url"),
        ({"adapter": "mock", "model": "m", "temprature": 0.1}, "Extra inputs"),
        ({"adapter": "vertex", "model": "m"}, "adapter"),
        ({"adapter": "mock", "model": "m", "model_file_sha256": "abc"}, "model_file_sha256"),
    ],
)
def test_bad_configs_are_rejected(fields: dict, match: str) -> None:
    with pytest.raises(ValidationError, match=match):
        SystemConfig.model_validate({"system_id": "x"} | fields)
