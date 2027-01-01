"""Layer configs (`configs/layer/*.yaml`): which stages run. The file name names the setup."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator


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
    # Layer 0.2. Off by default, so the setups of the first layer stay what they were.
    evidence: bool = False  # look figures up in whole documents, and correct source numbers
    company_search: bool = False  # search only the reports of the company in the question
    stop_at_sources: bool = False  # end the reply where the model starts its own source list
    # Layer 0.3: figures of company reports.
    report_reader: bool = False  # more styles of report, sums in any direction, proven gaps
    second_reader: bool = False  # the model copies the figures that code could not read

    @model_validator(mode="after")
    def _needs_its_stage(self) -> LayerConfig:
        if self.evidence and not self.verifier:
            raise ValueError("`evidence` is part of the verifier")
        if self.company_search and not (self.retrieval and self.period_guard):
            raise ValueError("`company_search` needs `retrieval` and `period_guard`")
        if self.report_reader and not self.period_guard:
            raise ValueError("`report_reader` is part of the period guard")
        if self.second_reader and not self.report_reader:
            raise ValueError("`second_reader` needs `report_reader`")
        return self

    @property
    def uses_tools(self) -> bool:
        return self.clock or self.retrieval or self.period_guard


def load_layer_config(path: Path) -> LayerConfig:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or set(data) != {"layer"} or not isinstance(data["layer"], dict):
        raise ValueError(f"{path.name}: expected one top-level key, `layer`")
    return LayerConfig(name=path.stem, **data["layer"])
