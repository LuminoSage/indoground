"""The corpus source list, `configs/corpus.yaml` (SPEC 12).

The file names every official document the retriever may use. It is published; the documents
themselves are not. A source is fetched by code (`fetch: auto`), through the BPS WebAPI
(`fetch: bps_api`), or saved by a person as `data/corpus/raw/<id>.html` or `.pdf` (`fetch: manual`).
"""

from __future__ import annotations

import datetime as dt
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit, urlunsplit

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from indoground.allowlist import Allowlist
from indoground.schema import Item, PeriodCode

SourceId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=80)]
SourceType = Literal["html", "pdf", "json"]


class CorpusSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: SourceId
    title: str = Field(min_length=1)
    publisher: str = Field(min_length=1)
    url: str = Field(pattern=r"^https://")
    type: SourceType
    fetch: Literal["auto", "manual", "bps_api"] = "auto"
    # How a JSON file is turned into text.
    reader: Literal["bmkg_gempa", "bps_pressrelease"] | None = None
    # Release id in the BPS WebAPI (`indoground corpus bps-list`); not the number in the page URL.
    bps_id: str | None = None
    # CSS selector of the article, for pages where the automatic choice picks the wrong part.
    selector: str | None = None
    period: PeriodCode | None = None
    published: dt.date | None = None
    license_note: str = Field(min_length=1)
    added_by: str = Field(min_length=1)
    note: str | None = None

    @model_validator(mode="after")
    def _check(self) -> CorpusSource:
        if self.type == "json" and self.reader is None:
            raise ValueError(f"{self.id}: a json source needs a reader")
        if self.fetch == "bps_api" and self.reader != "bps_pressrelease":
            raise ValueError(f"{self.id}: bps_api sources use reader bps_pressrelease")
        return self


class CorpusConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The corpus is frozen on this date: nothing published or saved later may be in it.
    snapshot: dt.date
    sources: list[CorpusSource]

    @model_validator(mode="after")
    def _unique(self) -> CorpusConfig:
        for field, values in (
            ("id", [s.id for s in self.sources]),
            ("url", [normalize_url(s.url) for s in self.sources]),
        ):
            repeated = sorted(value for value, count in Counter(values).items() if count > 1)
            if repeated:
                raise ValueError(f"repeated {field}: {', '.join(repeated)}")
        return self

    def by_url(self) -> dict[str, CorpusSource]:
        return {normalize_url(source.url): source for source in self.sources}


def normalize_url(url: str) -> str:
    """The form used to match an item's source with a corpus source."""
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").removeprefix("www.")
    return urlunsplit(("https", host, parts.path.rstrip("/"), parts.query, ""))


def load_corpus_config(path: Path) -> CorpusConfig:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return CorpusConfig.model_validate(data)


def config_problems(
    config: CorpusConfig, allowlist: Allowlist, items: Iterable[Item] = ()
) -> list[str]:
    """Rules that need more than one file: official hosts only, and nothing after the snapshot."""
    problems = []
    for source in config.sources:
        if not allowlist.allows_url(source.url):
            problems.append(f"{source.id}: {urlsplit(source.url).hostname} is not an official host")
        if source.published and source.published > config.snapshot:
            problems.append(
                f"{source.id}: published {source.published}, after the snapshot {config.snapshot}"
            )
    for item in items:
        if item.status == "ready" and item.as_of and item.as_of > config.snapshot:
            problems.append(f"{item.id}: as_of {item.as_of} is after the snapshot")
    return problems


def item_sources(item: Item, config: CorpusConfig) -> list[CorpusSource]:
    """The corpus sources behind an item's gold answer."""
    known = config.by_url()
    urls = dict.fromkeys(normalize_url(source.url) for source in item.provenance.sources)
    return [known[url] for url in urls if url in known]
