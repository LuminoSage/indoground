"""Run folders, the `runs/LATEST` pointer, the generation cache, and pack/unpack (SPEC 7).

A run lives in `runs/<run_id>/`: `generations.jsonl`, `manifest.json`, `log.txt`.
Successful generations are also appended to a per-system cache,
`data/cache/generations/<system_id>.jsonl`, keyed by (system_id, mode, item_id, prompt_hash),
so the same prompt is never sent to the same system twice unless `--force` is given.
"""

from __future__ import annotations

import datetime as dt
import re
import shutil
import zipfile
from pathlib import Path, PurePosixPath

from indoground.io import dumps_line, iter_jsonl
from indoground.schema import Generation

LATEST_FILE = "LATEST"
GENERATIONS_FILE = "generations.jsonl"
MANIFEST_FILE = "manifest.json"
LOG_FILE = "log.txt"
SCORES_FILE = "scores.jsonl"
_SAFE = re.compile(r"[^A-Za-z0-9._-]+")

CacheKey = tuple[str, str, str, str]  # system_id, mode, item_id, prompt_hash


class RunStoreError(ValueError):
    pass


def generation_key(generation: Generation) -> CacheKey:
    return (generation.system_id, generation.mode, generation.item_id, generation.prompt_hash)


# --- Run ids and LATEST ---------------------------------------------------------------------


def new_run_id(runs_dir: Path, system_id: str, mode: str, now: dt.datetime) -> str:
    base = f"{now:%Y%m%d-%H%M%S}-{_SAFE.sub('-', system_id)}-{mode}"
    run_id, counter = base, 2
    while (runs_dir / run_id).exists():
        run_id, counter = f"{base}-{counter}", counter + 1
    return run_id


def write_latest(runs_dir: Path, run_id: str) -> None:
    runs_dir.mkdir(parents=True, exist_ok=True)
    (runs_dir / LATEST_FILE).write_text(run_id + "\n", encoding="utf-8", newline="\n")


def resolve_run_id(runs_dir: Path, run_id: str) -> str:
    """Accept `latest` anywhere a run id is expected."""
    if run_id != "latest":
        return run_id
    pointer = runs_dir / LATEST_FILE
    if not pointer.is_file():
        raise RunStoreError(f"no {LATEST_FILE} file in {runs_dir}; run `indoground gen` first")
    return pointer.read_text(encoding="utf-8").strip()


# --- Generations ----------------------------------------------------------------------------


def read_generations(path: Path) -> list[Generation]:
    if not path.is_file():
        return []
    return [Generation.model_validate(record.data) for record in iter_jsonl(path)]


def latest_per_key(generations: list[Generation]) -> dict[CacheKey, Generation]:
    """Later lines win, so a retry that succeeded replaces the error before it."""
    return {generation_key(g): g for g in generations}


def append_generation(path: Path, generation: Generation) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(dumps_line(generation.model_dump(mode="json")) + "\n")


def write_generations(path: Path, generations: list[Generation]) -> None:
    ordered = sorted(generations, key=lambda g: (g.item_id, g.mode, g.prompt_hash))
    tmp = path.with_suffix(".jsonl.tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as handle:
        for generation in ordered:
            handle.write(dumps_line(generation.model_dump(mode="json")) + "\n")
    tmp.replace(path)


class GenerationCache:
    """Append-only cache of successful generations for one system."""

    def __init__(self, cache_dir: Path, system_id: str) -> None:
        self.path = cache_dir / f"{_SAFE.sub('-', system_id)}.jsonl"
        self._entries = latest_per_key([g for g in read_generations(self.path) if g.error is None])

    def get(self, key: CacheKey) -> Generation | None:
        return self._entries.get(key)

    def put(self, generation: Generation) -> None:
        if generation.error is not None:
            raise ValueError("errors are not cached")
        append_generation(self.path, generation)
        self._entries[generation_key(generation)] = generation

    def __len__(self) -> int:
        return len(self._entries)


def locate_run(runs_dir: Path, reference: str) -> tuple[Path, str]:
    """Accept `latest`, a run id, or a path to a run folder (`runs/<id>`)."""
    as_path = Path(reference)
    if reference != "latest" and (as_path / MANIFEST_FILE).is_file():
        return as_path.parent, as_path.name
    run_id = resolve_run_id(runs_dir, reference)
    if not (runs_dir / run_id / MANIFEST_FILE).is_file():
        raise RunStoreError(f"no run {run_id} in {runs_dir}")
    return runs_dir, run_id


# --- Pack and unpack ------------------------------------------------------------------------


def pack_run(runs_dir: Path, run_id: str, out: Path | None = None) -> Path:
    run_dir = runs_dir / run_id
    if not run_dir.is_dir():
        raise RunStoreError(f"no run folder {run_dir}")
    out = out or runs_dir / f"{run_id}.zip"
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(run_dir.rglob("*")):
            if path.is_file():
                archive.write(path, PurePosixPath(run_id, *path.relative_to(run_dir).parts))
    return out


def _run_id_of(archive: zipfile.ZipFile) -> str:
    """The single top-level folder of the archive. Refuses paths that could escape it."""
    tops = set()
    for name in archive.namelist():
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name:
            raise RunStoreError(f"unsafe path in archive: {name}")
        tops.add(path.parts[0])
    if len(tops) != 1:
        raise RunStoreError(f"archive must hold exactly one run folder, found {sorted(tops)}")
    run_id = tops.pop()
    if _SAFE.sub("-", run_id) != run_id:
        raise RunStoreError(f"unexpected run folder name: {run_id}")
    return run_id


def unpack_run(archive_path: Path, runs_dir: Path, force: bool = False) -> str:
    with zipfile.ZipFile(archive_path) as archive:
        run_id = _run_id_of(archive)
        target = runs_dir / run_id
        if target.exists():
            if not force:
                raise RunStoreError(f"run {run_id} already exists; pass --force to replace it")
            shutil.rmtree(target)
        runs_dir.mkdir(parents=True, exist_ok=True)
        root = runs_dir.resolve()
        for member in archive.infolist():
            destination = (runs_dir / member.filename).resolve()
            if root not in destination.parents:
                raise RunStoreError(f"unsafe path in archive: {member.filename}")
        archive.extractall(runs_dir)
    return run_id
