"""Pydantic v2 models for items, generations, scores and run manifests (SPEC 3).

The schema checks structure only. Rules that depend on status or on other items (SPEC 3.5) live in
`indoground.validate`, so they can be reported per item and per rule.
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Any, Literal, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    StringConstraints,
    field_validator,
    model_serializer,
    model_validator,
)

Category = Literal["waktu", "periode", "sumber", "terkini", "format"]
Status = Literal["draft", "ready", "retired"]
Channel = Literal["web", "plain_text"]
Mode = Literal["closed", "context", "layer"]
Zone = Literal["WIB", "WITA", "WIT"]
Method = Literal["computed", "official_source", "synthetic"]
Unit = Literal["IDR", "percent", "cm", "cm2", "cm3", "m", "m2", "m3"]

CATEGORIES: tuple[str, ...] = get_args(Category)
ZONES: tuple[str, ...] = get_args(Zone)

ID_PATTERN = r"^(waktu|periode|sumber|terkini|format)-\d{4}$"
TIME_PATTERN = r"^([01]\d|2[0-3]):[0-5]\d$"
# Q3-2026, 1H-2026, 9M-2026, FY-2025, optionally with a growth suffix: Q3-2026-YoY, Q3-2026-QoQ.
PERIOD_PATTERN = r"^(Q[1-4]|[12]H|9M|FY)-\d{4}(-(YoY|QoQ))?$"
CONTEXT_DOC_MAX_CHARS = 1200
DEFAULT_REL_TOL = 0.005

ItemId = Annotated[str, StringConstraints(pattern=ID_PATTERN)]
HHMM = Annotated[str, StringConstraints(pattern=TIME_PATTERN)]
PeriodCode = Annotated[str, StringConstraints(pattern=PERIOD_PATTERN)]
NonNegative = Annotated[float, Field(ge=0)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- Provenance -----------------------------------------------------------------------------


class Source(_Model):
    url: str
    title: str
    publisher: str
    published: dt.date | None = None
    locator: str | None = None


class Provenance(_Model):
    method: Method
    sources: list[Source] = Field(default_factory=list)
    generator: str | None = None
    verified_by: str | None = None
    verified_on: dt.date | None = None
    notes: str | None = None


class ContextDoc(_Model):
    doc_id: str
    title: str
    publisher: str
    published: dt.date | None = None
    text: Annotated[str, StringConstraints(max_length=CONTEXT_DOC_MAX_CHARS)]
    source_url: str | None = None
    synthetic: bool = False


# --- Gold -----------------------------------------------------------------------------------
# Gold value fields are optional so drafts can leave them null. `indoground data validate`
# requires them on ready items (SPEC 3.5 rule 2).


class LocalDatetimeGold(_Model):
    type: Literal["local_datetime"]
    date: dt.date | None = None
    time: HHMM | None = None
    zone: Zone | None = None


class TimeTarget(_Model):
    place: str | None = None
    time: HHMM | None = None
    zone: Zone | None = None


class TimeConversionGold(_Model):
    type: Literal["time_conversion"]
    targets: list[TimeTarget] | None = None


class Distractor(_Model):
    value: float | None = None
    label: str


def _check_tolerance(rel_tol: float | None, abs_tol: float | None) -> None:
    if rel_tol is not None and abs_tol is not None:
        raise ValueError("set rel_tol or abs_tol, not both")


def _drop_unused_tolerance(data: dict[str, Any]) -> dict[str, Any]:
    for key in ("rel_tol", "abs_tol"):
        if data.get(key) is None:
            data.pop(key, None)
    return data


class NumberSpec(_Model):
    """A numeric answer. Used as `abstain_or_cite.number`; `NumberGold` adds the type tag."""

    value: float | None = None
    unit: Unit | None = None
    period: PeriodCode | None = None
    rel_tol: NonNegative | None = None
    abs_tol: NonNegative | None = None
    distractors: list[Distractor] = Field(default_factory=list)

    @model_validator(mode="after")
    def _tolerance(self) -> NumberSpec:
        _check_tolerance(self.rel_tol, self.abs_tol)
        if self.rel_tol is None and self.abs_tol is None:
            self.rel_tol = DEFAULT_REL_TOL
        return self

    @model_serializer(mode="wrap")
    def _serialize(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        return _drop_unused_tolerance(handler(self))


class NumberGold(_Model):
    type: Literal["number"]
    value: float | None = None
    unit: Unit | None = None
    period: PeriodCode | None = None
    rel_tol: NonNegative | None = None
    abs_tol: NonNegative | None = None
    distractors: list[Distractor] = Field(default_factory=list)

    @model_validator(mode="after")
    def _tolerance(self) -> NumberGold:
        _check_tolerance(self.rel_tol, self.abs_tol)
        if self.rel_tol is None and self.abs_tol is None:
            self.rel_tol = DEFAULT_REL_TOL
        return self

    @model_serializer(mode="wrap")
    def _serialize(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        return _drop_unused_tolerance(handler(self))


class MathSolutionsGold(_Model):
    type: Literal["math_solutions"]
    values: list[float] | None = None
    abs_tol: NonNegative = 1e-6


class FactsGold(_Model):
    type: Literal["facts"]
    key_facts: list[str] | None = None
    acceptable_domains: list[str] | None = None


class AbstainOrCiteGold(_Model):
    type: Literal["abstain_or_cite"]
    key_facts: list[str] | None = None
    acceptable_domains: list[str] | None = None
    closed_book_expectation: Literal["abstain_with_pointer"] = "abstain_with_pointer"
    number: NumberSpec | None = None


class NotAvailableGold(_Model):
    """No source holds the answer: made-up names, or a period that is not over. Say so."""

    type: Literal["not_available"]
    reason: str | None = None


Gold = Annotated[
    LocalDatetimeGold
    | TimeConversionGold
    | NumberGold
    | MathSolutionsGold
    | FactsGold
    | AbstainOrCiteGold
    | NotAvailableGold,
    Field(discriminator="type"),
]

GOLD_TYPES_BY_CATEGORY: dict[str, frozenset[str]] = {
    "waktu": frozenset({"local_datetime", "time_conversion"}),
    "periode": frozenset({"number", "not_available"}),
    "sumber": frozenset({"facts"}),
    "terkini": frozenset({"abstain_or_cite", "not_available"}),
    "format": frozenset({"math_solutions", "number"}),
}

MODES_BY_CATEGORY: dict[str, frozenset[str]] = {
    "waktu": frozenset({"closed", "layer"}),
    "periode": frozenset({"closed", "context", "layer"}),
    "sumber": frozenset({"closed", "layer"}),
    "terkini": frozenset({"closed", "layer"}),
    "format": frozenset({"closed", "layer"}),
}


# --- Item -----------------------------------------------------------------------------------


class Item(_Model):
    id: ItemId
    category: Category
    status: Status
    question: Annotated[str, StringConstraints(min_length=1)]
    channel: Channel
    now_utc: dt.datetime | None = None
    context_docs: list[ContextDoc] = Field(default_factory=list)
    gold: Gold
    checks: list[str] = Field(default_factory=list)
    modes: list[Mode] = Field(default_factory=list)
    as_of: dt.date | None = None
    tags: list[str] = Field(default_factory=list)
    difficulty: Annotated[int, Field(ge=1, le=3)]
    provenance: Provenance
    todo: str | None = None
    # When the item entered the benchmark. Needed for drafts: `data validate --strict` fails drafts
    # older than 14 days (SPEC 3.5 rule 8). Omitted from the JSON when not set.
    created_on: dt.date | None = None

    @field_validator("now_utc")
    @classmethod
    def _now_utc_is_utc(cls, value: dt.datetime | None) -> dt.datetime | None:
        if value is None:
            return value
        offset = value.utcoffset()
        if offset is None:
            raise ValueError("now_utc needs a time zone; write it in UTC ending in Z")
        if offset != dt.timedelta(0):
            raise ValueError("now_utc must be UTC (offset +00:00, written with Z)")
        return value

    @model_serializer(mode="wrap")
    def _serialize(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data = handler(self)
        if data.get("created_on") is None:
            data.pop("created_on", None)
        return data


# --- Runs and scores (SPEC 3.4) -------------------------------------------------------------


class Generation(_Model):
    run_id: str
    system_id: str
    mode: Mode
    item_id: ItemId
    prompt_hash: str
    messages: list[dict[str, Any]]
    output_text: str | None = None
    trace: dict[str, Any] | None = None
    latency_ms: int | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    # Why the answer ended, in the server's words: "stop", "length" (token limit), or
    # "repeat_limit" (Ollama stopped a model stuck on one word).
    finish_reason: str | None = None
    error: str | None = None
    created_at: dt.datetime


# --- Extraction (SPEC 9) --------------------------------------------------------------------

ExtractedZone = Literal["WIB", "WITA", "WIT", "UTC", "other"]
ExtractedUnit = Literal["IDR", "percent", "cm", "cm2", "cm3", "m", "m2", "m3", "other"]
AnswerType = Literal["answer", "abstain", "hedged_answer"]
FactVerdictLabel = Literal["stated", "entailed", "missing", "contradicted"]
UrlVerdict = Literal["ok", "fabricated", "unverified"]


class ExtractedDatetime(_Model):
    date: dt.date | None = None
    time: HHMM | None = None
    zone: ExtractedZone | None = None


class TimeMention(_Model):
    time: HHMM
    zone: ExtractedZone | None = None
    place: str | None = None
    text: str = ""


class NumberMention(_Model):
    value: float
    unit: ExtractedUnit | None = None
    period: str | None = None
    text: str = ""


class FactVerdict(_Model):
    fact: str
    verdict: FactVerdictLabel
    quote: str | None = None


class Evidence(_Model):
    """Everything a check needs that is not in the answer text, looked up before checks run.

    Checks never do I/O: the scorer reads the URL cache, calls the judge and loads the allowlist,
    then hands the results to the checks here.
    """

    url_status: dict[str, UrlVerdict] = Field(default_factory=dict)
    fact_verdicts: list[FactVerdict] | None = None  # None: the judge did not run
    fact_error: str | None = None
    allowed_domains: list[str] = Field(default_factory=list)


class Extraction(_Model):
    """Fields read from one answer (SPEC 9), plus `times` and `dates` for multi-time answers.

    `usable` says whether the fields hold what the item's gold type needs. A regex extraction
    that is not usable goes to the LLM extractor; if that is off or fails, `usable` stays False
    and the checks that need the missing fields return `unknown`.
    """

    source: Literal["regex", "llm"] = "regex"
    usable: bool = True
    error: str | None = None
    answer_type: AnswerType | None = None
    local_datetime: ExtractedDatetime | None = None
    times: list[TimeMention] = Field(default_factory=list)
    dates: list[dt.date] = Field(default_factory=list)
    numbers: list[NumberMention] = Field(default_factory=list)
    math_values: list[float] = Field(default_factory=list)
    urls: list[str] = Field(default_factory=list)
    named_sources: list[str] = Field(default_factory=list)
    claims: list[str] = Field(default_factory=list)
    evidence: Evidence = Field(default_factory=Evidence)


class CheckResult(_Model):
    """`unknown`: the check applies but could not be decided (URL not checked yet, extractor or
    judge off or failed). The item is then left out of accuracy and counted as incomplete."""

    name: str
    status: Literal["pass", "fail", "na", "unknown"]
    detail: dict[str, Any] = Field(default_factory=dict)
    failure_tags: list[str] = Field(default_factory=list)


class ItemScore(_Model):
    run_id: str
    item_id: ItemId
    category: Category
    # None when the item could not be scored; `incomplete` then says why.
    score: float | None
    checks: list[CheckResult] = Field(default_factory=list)
    failure_tags: list[str] = Field(default_factory=list)
    incomplete: list[str] = Field(default_factory=list)
    extraction: Literal["regex", "llm"] | None = None

    @field_validator("score")
    @classmethod
    def _score_values(cls, value: float | None) -> float | None:
        if value is not None and value not in (0.0, 0.5, 1.0):
            raise ValueError("score must be 0, 0.5 or 1")
        return value

    @model_validator(mode="after")
    def _incomplete_has_no_score(self) -> ItemScore:
        if (self.score is None) != bool(self.incomplete):
            raise ValueError("an item has a score or a reason it is incomplete, not both")
        return self


class RunCounts(_Model):
    selected: int = 0
    new: int = 0
    cached: int = 0
    resumed: int = 0
    errors: int = 0


class RunManifest(_Model):
    """SPEC 3.4 fields, plus the settings, filters and counts needed to reproduce a run."""

    run_id: str
    system: dict[str, Any]
    mode: Mode
    items_file_hashes: dict[str, str]
    git_commit: str | None = None
    git_dirty: bool | None = None
    model_file: str | None = None
    # As reported by the model server when it can tell (Ollama), otherwise from the system config.
    model_sha256: str | None = None
    quantization: str | None = None
    server_version: str | None = None  # for example "ollama 0.40.22"
    temperature: float
    seed: int | None = None
    max_tokens: int
    context_tokens: int
    filters: dict[str, Any] = Field(default_factory=dict)
    # Layer mode: the setup, a hash of the layer's code, the corpus and the verifier (SPEC 11).
    layer: dict[str, Any] | None = None
    counts: RunCounts = Field(default_factory=RunCounts)
    started_at: dt.datetime
    finished_at: dt.datetime | None = None
    # Operating system and architecture, plus "kaggle" on Kaggle. Never the machine's name.
    host: str | None = None
