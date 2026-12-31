"""System configs in configs/systems/ load and are pinned."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from indoground.config import SystemConfig, load_system_config
from indoground.paths import REPO_ROOT, SYSTEMS_DIR

CONFIGS = sorted(SYSTEMS_DIR.glob("*.yaml"))
BENCHMARK_SYSTEMS = {"sahabat9b-q8", "gemma2-9b-q8", "sealion3-9b-q8"}
PAIR_27B = ("goto27b_q4", "gemma3_27b_q4")  # GoTo's newest model and the model it was made from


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


def test_the_27b_models_differ_only_in_their_weights() -> None:
    goto, gemma = (load_system_config(SYSTEMS_DIR / f"{name}.yaml") for name in PAIR_27B)
    own = {"system_id", "model", "model_file_sha256", "upstream", "notes"}
    assert goto.model_dump(exclude=own) == gemma.model_dump(exclude=own)
    assert goto.quantization == "Q4_K_M" and goto.context_tokens == 8192
    assert goto.system_role == "merge"  # the same prompts as for the 9B systems
    for name, config in zip(PAIR_27B, (goto, gemma), strict=True):
        text = (SYSTEMS_DIR / f"{name}.yaml").read_text(encoding="utf-8")
        upstream = re.search(r"# .*sha256\s+([0-9a-f]{64})", text)
        assert upstream and config.model_file_sha256 == upstream[1]
        assert config.model.endswith(":Q4_K_M")
    assert goto.model_file_sha256 != gemma.model_file_sha256


def test_chat_templates_exist_and_are_the_noted_text() -> None:
    named = {t for path in CONFIGS if (t := load_system_config(path).chat_template)}
    assert named == {"configs/templates/gemma.modelfile"}
    text = (REPO_ROOT / named.pop()).read_text(encoding="utf-8")
    template = re.search(r'^TEMPLATE """(.*?)"""$', text, re.M | re.S)
    noted = re.search(r"^#\s+([0-9a-f]{64})$", text, re.M)
    assert template and noted
    assert hashlib.sha256(template[1].encode()).hexdigest() == noted[1]
    stops = re.findall(r'^PARAMETER stop "(.*)"$', text, re.M)
    assert stops == ["<start_of_turn>", "<end_of_turn>"]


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
