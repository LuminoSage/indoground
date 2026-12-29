"""Generation runner (SPEC 7).

For each ready item valid for the mode: build the prompt, then take the first of
1. the generation already in this run (resuming a crashed run),
2. the cached generation for the same (system_id, mode, item_id, prompt_hash), unless `force`,
3. a new model call, retried up to `retries` times with backoff.
A call that still fails is recorded with its error and the run moves on.

In layer mode the grounding layer builds the prompt and may call the model more than once per item
(routing, one correction). Single calls are cached too, by messages and settings, so two setups that
ask the model the same thing share the answer.

Every generation is appended to the run file as soon as it exists, so a crash loses at most the
calls in flight. At the end the file is rewritten with one line per item, sorted by item id.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import platform
import subprocess
import threading
import time
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

from indoground.config import GENERATION, GenerationSettings, SystemConfig
from indoground.io import read_items, sha256_file
from indoground.itemstore import load_all
from indoground.layer.pipeline import LayerInput, LayerPipeline, Messages, Prepared, finish_reason
from indoground.llmcache import JsonlCache, cache_key
from indoground.models.base import ChatModel, ChatResult, ModelError, ServingInfo
from indoground.paths import REPO_ROOT
from indoground.prompting import PROMPT_MODES, build_messages, prompt_hash
from indoground.runstore import (
    GENERATIONS_FILE,
    LOG_FILE,
    MANIFEST_FILE,
    GenerationCache,
    append_generation,
    generation_key,
    latest_per_key,
    new_run_id,
    read_generations,
    resolve_run_id,
    write_generations,
    write_latest,
)
from indoground.schema import CATEGORIES, Generation, Item, RunCounts, RunManifest

DEFAULT_RETRIES = 2


class RunnerError(ValueError):
    pass


class CallFailed(RuntimeError):
    """The model did not answer, not even after the retries."""


@dataclass
class RunRequest:
    system: SystemConfig
    mode: str
    items_path: Path
    runs_dir: Path
    cache_dir: Path
    category: str | None = None
    limit: int | None = None
    per_category: int | None = None
    run_id: str | None = None
    force: bool = False
    concurrency: int = 1
    retries: int = DEFAULT_RETRIES
    settings: GenerationSettings = GENERATION
    layer: LayerPipeline | None = None

    @property
    def label(self) -> str:
        """The mode as run ids show it: `closed`, `layer-full`."""
        return f"{self.mode}-{self.layer.config.name}" if self.layer else self.mode


@dataclass
class RunResult:
    run_id: str
    run_dir: Path
    counts: RunCounts
    errors: list[str] = field(default_factory=list)


def _utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC).replace(microsecond=0)


def load_items(path: Path) -> list[Item]:
    if path.is_file():
        return read_items(path)
    return [item for items in load_all(path).values() for item in items]


def select_items(
    items: list[Item],
    mode: str,
    category: str | None = None,
    limit: int | None = None,
    per_category: int | None = None,
) -> list[Item]:
    chosen = sorted(
        (
            item
            for item in items
            if item.status == "ready"
            and mode in item.modes
            and (category is None or item.category == category)
        ),
        key=lambda item: item.id,
    )
    if per_category is not None:
        by_category = [[i for i in chosen if i.category == name] for name in CATEGORIES]
        chosen = sorted(
            (item for group in by_category for item in group[:per_category]), key=lambda i: i.id
        )
    return chosen[:limit] if limit is not None else chosen


def items_file_hashes(path: Path) -> dict[str, str]:
    files = [path] if path.is_file() else sorted(path.glob("*.jsonl"))
    hashes = {}
    for file in files:
        try:
            name = file.resolve().relative_to(REPO_ROOT).as_posix()
        except ValueError:
            name = file.name
        hashes[name] = sha256_file(file)
    return hashes


def git_state() -> tuple[str | None, bool | None]:
    def run(*args: str) -> str | None:
        try:
            done = subprocess.run(
                ["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, check=True
            )
        except (OSError, subprocess.CalledProcessError):
            return None
        return done.stdout.strip()

    commit = run("rev-parse", "HEAD")
    status = run("status", "--porcelain")
    return commit, (bool(status) if status is not None else None)


def host_description() -> str:
    """Operating system and architecture only: manifests are published, machine names are not."""
    host = f"{platform.system()} {platform.machine()}".strip()
    if os.environ.get("KAGGLE_KERNEL_RUN_TYPE"):
        host += " (kaggle)"
    return host


class _RunWriter:
    """Thread-safe appends to the run file, log and cache."""

    def __init__(self, run_dir: Path, cache: GenerationCache) -> None:
        self.run_file = run_dir / GENERATIONS_FILE
        self.log_file = run_dir / LOG_FILE
        self.cache = cache
        self._lock = threading.Lock()

    def record(self, generation: Generation, source: str, cache_it: bool) -> None:
        with self._lock:
            append_generation(self.run_file, generation)
            if cache_it:
                self.cache.put(generation)
            status = "error" if generation.error else source
            line = (
                f"{_utcnow():%Y-%m-%dT%H:%M:%SZ} {generation.item_id} {status} "
                f"{generation.latency_ms or 0}ms"
            )
            if generation.error:
                line += f" {generation.error}"
            with self.log_file.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(line + "\n")


def _call_with_retries(
    model: ChatModel,
    messages: Messages,
    request: RunRequest,
    sleep: Callable[[float], None],
    max_tokens: int,
    stop: Sequence[str] = (),
) -> ChatResult:
    """Raises `CallFailed` after the last attempt."""
    last_error = ""
    more = {"stop": list(stop)} if stop else {}
    for attempt in range(request.retries + 1):
        try:
            return model.chat(
                messages,
                temperature=request.settings.temperature,
                max_tokens=max_tokens,
                seed=request.settings.seed,
                timeout_s=request.system.timeout_s,
                **more,
            )
        except Exception as exc:  # noqa: BLE001 - any failure is recorded, the run goes on
            last_error = f"{type(exc).__name__}: {exc}"
            if attempt < request.retries:
                sleep(2.0**attempt)
    raise CallFailed(f"failed after {request.retries + 1} attempts: {last_error}")


class _CachedCalls:
    """Model calls in layer mode, stored by messages and settings."""

    def __init__(
        self, model: ChatModel, request: RunRequest, sleep: Callable[[float], None]
    ) -> None:
        self.model, self.request, self.sleep = model, request, sleep
        self.settings = request.settings.as_dict(request.system.context_tokens)
        self.cache = JsonlCache(request.cache_dir / "calls" / f"{request.system.system_id}.jsonl")

    def __call__(self, messages: Messages, max_tokens: int, stop: Sequence[str] = ()) -> ChatResult:
        system_id = self.request.system.system_id
        settings = self.settings | {"max_tokens": max_tokens}
        if stop:  # left out otherwise: the key of a plain call stays what it was
            settings["stop"] = list(stop)
        key = cache_key(system_id, messages, settings)
        stored = None if self.request.force else self.cache.get(key)
        if stored is not None:
            return ChatResult(**stored)
        result = _call_with_retries(
            self.model, messages, self.request, self.sleep, max_tokens, stop
        )
        reason = finish_reason(result)
        kept = replace(result, raw={"done_reason": reason} if reason else {})
        self.cache.put(key, asdict(kept), system_id)
        return kept


def _total(values: Iterable[int | None]) -> int | None:
    known = [value for value in values if value is not None]
    return sum(known) if known else None


def check_serving(system: SystemConfig, model: ChatModel) -> ServingInfo:
    """Ask the server what it serves, and refuse to run if it is not the pinned model file."""
    lookup = getattr(model, "serving_info", None)
    if lookup is None:
        return ServingInfo(model_file_sha256=system.model_file_sha256)
    try:
        info: ServingInfo = lookup()
    except ModelError as exc:
        raise RunnerError(str(exc)) from exc
    pinned, served = system.model_file_sha256, info.model_file_sha256
    if pinned and served and pinned != served:
        raise RunnerError(
            f"{system.system_id}: the config pins model file sha256 {pinned}, "
            f"but the server has {served}"
        )
    return ServingInfo(info.server_version, served or pinned)


def _same_layer(about: dict | None) -> dict | None:
    """What must match to resume a run; newer library versions are fine."""
    return {k: v for k, v in about.items() if k != "versions"} if about else None


def run_generation(
    request: RunRequest,
    model: ChatModel,
    *,
    items: list[Item] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    now: Callable[[], dt.datetime] = _utcnow,
) -> RunResult:
    layer = request.layer
    if request.mode not in (*PROMPT_MODES, "layer"):
        raise RunnerError(f"unknown mode {request.mode!r}")
    if (request.mode == "layer") != (layer is not None):
        raise RunnerError("layer mode needs a layer, and only layer mode takes one")
    if request.concurrency < 1:
        raise RunnerError("concurrency must be at least 1")

    system = request.system
    serving = check_serving(system, model)
    every_item = items if items is not None else load_items(request.items_path)
    selected = select_items(
        every_item, request.mode, request.category, request.limit, request.per_category
    )

    if request.run_id:
        run_id = resolve_run_id(request.runs_dir, request.run_id)
    else:
        run_id = new_run_id(request.runs_dir, system.system_id, request.label, now())
    run_dir = request.runs_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    manifest_path = run_dir / MANIFEST_FILE
    previous = (
        RunManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
        if manifest_path.is_file()
        else None
    )
    if previous is not None and (previous.system["system_id"], previous.mode) != (
        system.system_id,
        request.mode,
    ):
        raise RunnerError(
            f"run {run_id} is {previous.system['system_id']} / {previous.mode}; "
            f"cannot resume it as {system.system_id} / {request.mode}"
        )
    if (
        previous is not None
        and previous.model_sha256
        and serving.model_file_sha256
        and previous.model_sha256 != serving.model_file_sha256
    ):
        raise RunnerError(
            f"run {run_id} used model file sha256 {previous.model_sha256}; the server now has "
            f"{serving.model_file_sha256}. Start a new run instead of resuming."
        )

    about_layer = json.loads(json.dumps(layer.describe())) if layer else None
    if previous is not None and _same_layer(previous.layer) != _same_layer(about_layer):
        raise RunnerError(
            f"run {run_id} used another layer setup, layer code or corpus. "
            "Start a new run instead of resuming."
        )

    commit, dirty = git_state()
    settings = request.settings.as_dict(system.context_tokens)
    manifest = RunManifest(
        run_id=run_id,
        system=system.model_dump(mode="json"),
        mode=request.mode,
        items_file_hashes=items_file_hashes(request.items_path),
        git_commit=commit,
        git_dirty=dirty,
        model_file=system.model,
        model_sha256=serving.model_file_sha256,
        quantization=system.quantization,
        server_version=serving.server_version,
        temperature=request.settings.temperature,
        seed=request.settings.seed,
        max_tokens=request.settings.max_tokens,
        context_tokens=system.context_tokens,
        filters={
            "category": request.category,
            "limit": request.limit,
            "per_category": request.per_category,
            "force": request.force,
        },
        layer=about_layer,
        started_at=previous.started_at if previous else now(),
        host=host_description(),
    )
    manifest_path.write_text(manifest.model_dump_json(indent=2) + "\n", encoding="utf-8")
    write_latest(request.runs_dir, run_id)

    in_run = latest_per_key(read_generations(run_dir / GENERATIONS_FILE))
    cache = GenerationCache(request.cache_dir, system.system_id)
    writer = _RunWriter(run_dir, cache)
    counts = RunCounts(selected=len(selected))
    errors: list[str] = []
    lock = threading.Lock()

    cached_call = _CachedCalls(model, request, sleep) if layer else None

    def fail(item: Item, messages: Messages, digest: str, error: str) -> None:
        generation = Generation(
            run_id=run_id,
            system_id=system.system_id,
            mode=request.mode,
            item_id=item.id,
            prompt_hash=digest,
            messages=messages,
            error=error,
            created_at=now(),
        )
        writer.record(generation, "new", cache_it=False)
        with lock:
            counts.errors += 1
            errors.append(f"{item.id}: {error}")

    def process(item: Item) -> None:
        prepared: Prepared | None = None
        if layer and cached_call:
            try:
                prepared = layer.prepare(LayerInput.of(item), cached_call)
            except CallFailed as exc:  # the router asked the model
                fail(item, [], "", str(exc))
                return
            about = settings | {"layer": layer.identity(prepared)}
            digest = prompt_hash(prepared.messages, about)
            messages = prepared.saved_messages()
        else:
            messages = build_messages(item, request.mode, system.system_role)
            digest = prompt_hash(messages, settings)
        key = (system.system_id, request.mode, item.id, digest)

        done = in_run.get(key)
        if done is not None and done.error is None and not request.force:
            with lock:
                counts.resumed += 1
            return
        cached = None if request.force else cache.get(key)
        if cached is not None:
            writer.record(cached.model_copy(update={"run_id": run_id}), "cached", cache_it=False)
            with lock:
                counts.cached += 1
            return

        try:
            if layer and cached_call and prepared:
                answer = layer.finish(prepared, cached_call)
                text, trace, calls = answer.text, answer.trace, answer.calls
                reason = answer.finish_reason
            else:
                result = _call_with_retries(
                    model, messages, request, sleep, request.settings.max_tokens
                )
                text, trace, calls, reason = result.text, None, [result], finish_reason(result)
        except CallFailed as exc:
            fail(item, messages, digest, str(exc))
            return
        generation = Generation(
            run_id=run_id,
            system_id=system.system_id,
            mode=request.mode,
            item_id=item.id,
            prompt_hash=digest,
            messages=messages,
            output_text=text,
            trace=trace,
            latency_ms=_total(call.latency_ms for call in calls),
            tokens_in=_total(call.tokens_in for call in calls),
            tokens_out=_total(call.tokens_out for call in calls),
            finish_reason=reason,
            created_at=now(),
        )
        writer.record(generation, "new", cache_it=True)
        with lock:
            counts.new += 1

    if request.concurrency == 1:
        for item in selected:
            process(item)
    else:
        with ThreadPoolExecutor(max_workers=request.concurrency) as pool:
            list(pool.map(process, selected))

    # One line per (mode, item, prompt): the latest attempt wins.
    final = latest_per_key(read_generations(run_dir / GENERATIONS_FILE))
    write_generations(run_dir / GENERATIONS_FILE, list(final.values()))

    manifest = manifest.model_copy(update={"counts": counts, "finished_at": now()})
    manifest_path.write_text(manifest.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return RunResult(run_id=run_id, run_dir=run_dir, counts=counts, errors=sorted(errors))


def summarize(result: RunResult) -> str:
    c = result.counts
    return (
        f"Run {result.run_id}: {c.selected} items, {c.new} new, {c.cached} from cache, "
        f"{c.resumed} already in run, {c.errors} errors"
    )


def read_manifest(run_dir: Path) -> dict:
    return json.loads((run_dir / MANIFEST_FILE).read_text(encoding="utf-8"))


__all__ = [
    "RunRequest",
    "RunResult",
    "RunnerError",
    "generation_key",
    "run_generation",
    "select_items",
    "summarize",
]
