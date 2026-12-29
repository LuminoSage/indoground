"""Layer configs (`configs/layer/*.yaml`): which stages run. The file name names the setup."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field


class LayerConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(pattern=r"^[a-z0-9_]+$")
    clock: bool
    retrieval: bool
    period_guard: bool
    verifier: bool
    formatter: bool
    top_k: int = Field(default=5, gt=0)
    max_retries: int = Field(default=1, ge=0)

    @property
    def uses_tools(self) -> bool:
        return self.clock or self.retrieval or self.period_guard


def load_layer_config(path: Path) -> LayerConfig:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or set(data) != {"layer"} or not isinstance(data["layer"], dict):
        raise ValueError(f"{path.name}: expected one top-level key, `layer`")
    return LayerConfig(name=path.stem, **data["layer"])
