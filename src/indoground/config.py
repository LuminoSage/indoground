"""System configs (`configs/systems/*.yaml`) and the fixed generation settings (SPEC 5, 6)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator


@dataclass(frozen=True)
class GenerationSettings:
    """Settings used for every benchmark generation (SPEC 5). Part of the prompt hash."""

    temperature: float = 0.0
    seed: int = 0
    max_tokens: int = 768

    def as_dict(self, context_tokens: int) -> dict[str, float | int]:
        return {
            "temperature": self.temperature,
            "seed": self.seed,
            "max_tokens": self.max_tokens,
            "context_tokens": context_tokens,
        }


GENERATION = GenerationSettings()


class SystemConfig(BaseModel):
    """One model setup. Unknown keys are rejected so a typo fails loudly."""

    model_config = ConfigDict(extra="forbid")

    system_id: str = Field(min_length=1)
    adapter: Literal["mock", "ollama", "openai_compat", "anthropic"]
    base_url: str | None = None
    model: str = Field(min_length=1)
    model_file_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    # For model files without a chat template: a file in configs/templates/ with the TEMPLATE and
    # stop texts. scripts/pull_models.sh adds it to the pulled model.
    chat_template: str | None = None
    quantization: str | None = None
    system_role: Literal["merge", "native"] = "native"
    context_tokens: int = Field(default=8192, gt=0)
    timeout_s: float = Field(default=600.0, gt=0)
    # Name of the environment variable holding an API key (openai_compat hosts that need one).
    api_key_env: str | None = None
    upstream: str | None = None
    license: str | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def _check(self) -> SystemConfig:
        if self.model.strip().upper() == "TODO":
            raise ValueError("model is still TODO; pin the exact model before running")
        if self.adapter in ("ollama", "openai_compat") and not self.base_url:
            raise ValueError(f"adapter {self.adapter} needs base_url")
        return self


def load_system_config(path: Path) -> SystemConfig:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return SystemConfig.model_validate(data)
