"""`indoground runs publish`: a copy of scored runs that can go into `results/` (SPEC 12).

Runs never store the passages a layer prompt held, but a model can copy them into its answer. The
corpus documents may not be republished, so a long stretch of copied words is replaced by a note
that names the passage. A figure or a sentence quoted from a source stays: that is the answer.
Scores are copied as they are, because they were given to the full answer.
"""

from __future__ import annotations

import re
import shutil
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Any

from indoground.corpus.build import CHUNKS_FILE, read_chunks
from indoground.io import sha256_file
from indoground.runstore import (
    GENERATIONS_FILE,
    LOG_FILE,
    MANIFEST_FILE,
    SCORES_FILE,
    RunStoreError,
    read_generations,
    write_generations,
)
from indoground.schema import Generation, RunManifest

COPIED_WORDS = 40  # copied words in a row; longer than a sentence that states a figure
# The trace holds an answer sentence by sentence. When a passage was copied, shorter pieces of
# that passage go as well, anywhere in the same record.
PIECE_WORDS = 8
_WORD = re.compile(r"\w+")

Phrases = Mapping[tuple[str, ...], str]


def phrases(passages: Mapping[str, str], size: int = COPIED_WORDS) -> Phrases:
    """Every run of `size` words in the passages, with the id of the passage it is from."""
    found: dict[tuple[str, ...], str] = {}
    for passage_id, text in passages.items():
        words = [word.lower() for word in _WORD.findall(text)]
        for start in range(len(words) - size + 1):
            found.setdefault(tuple(words[start : start + size]), passage_id)
    return found


def note(passage_id: str) -> str:
    return f"(teks tidak disimpan: {passage_id})"


def without_passages(
    text: str, known: Phrases, size: int = COPIED_WORDS
) -> tuple[str, dict[str, int]]:
    """The text with copied stretches replaced, and the words taken out per passage."""
    spans = list(_WORD.finditer(text))
    words = [match[0].lower() for match in spans]
    parts, done, removed, start = [], 0, Counter[str](), 0
    while start + size <= len(words):
        passage_id = known.get(tuple(words[start : start + size]))
        if passage_id is None:
            start += 1
            continue
        end = start + size
        while end < len(words) and tuple(words[end - size + 1 : end + 1]) in known:
            end += 1
        parts += [text[done : spans[start].start()], note(passage_id)]
        removed[passage_id] += end - start
        done, start = spans[end - 1].end(), end
    return "".join([*parts, text[done:]]), dict(removed)


def _clean(value: Any, known: Phrases, size: int, copied: set[str]) -> Any:
    """The same for every string in a prompt or a trace; adds the passages found to `copied`."""
    if isinstance(value, str):
        text, removed = without_passages(value, known, size)
        copied.update(removed)
        return text
    if isinstance(value, dict):
        return {key: _clean(child, known, size, copied) for key, child in value.items()}
    if isinstance(value, list):
        return [_clean(child, known, size, copied) for child in value]
    return value


@dataclass
class Passages:
    texts: Mapping[str, str]

    @cached_property
    def known(self) -> Phrases:
        return phrases(self.texts)

    def clean(self, generation: Generation) -> tuple[Generation, set[str]]:
        """The generation as it may be published, and the passages it had copied."""
        parts = {name: getattr(generation, name) for name in ("messages", "output_text", "trace")}
        copied: set[str] = set()
        _clean(parts, self.known, COPIED_WORDS, copied)
        if not copied:
            return generation, copied
        pieces = phrases({name: self.texts[name] for name in copied}, PIECE_WORDS)
        return generation.model_copy(update=_clean(parts, pieces, PIECE_WORDS, set())), copied


@dataclass
class Published:
    run_id: str
    folder: Path
    cleaned: list[str] = field(default_factory=list)  # items that lost copied text


def _passages_of(manifest: RunManifest, corpus_dir: Path) -> Passages:
    """The passages the run searched. Without exactly those, copied text could go unnoticed."""
    corpus = (manifest.layer or {}).get("corpus")
    if not corpus:
        return Passages({})
    path = corpus_dir / CHUNKS_FILE
    if not path.is_file():
        raise RunStoreError(f"{manifest.run_id} used documents, but {path} does not exist")
    if sha256_file(path) != corpus["chunks_sha256"]:
        raise RunStoreError(f"{manifest.run_id} used other documents than those in {corpus_dir}")
    return Passages({chunk.chunk_id: chunk.text for chunk in read_chunks(corpus_dir)})


def publish_run(run_dir: Path, out_dir: Path, corpus_dir: Path) -> Published:
    """Copy one scored run to `out_dir/<run id>`. Raises `RunStoreError` when it may not be."""
    for name in (MANIFEST_FILE, GENERATIONS_FILE, SCORES_FILE):
        if not (run_dir / name).is_file():
            raise RunStoreError(f"{run_dir.name} has no {name}; only scored runs are published")
    target = out_dir / run_dir.name
    if target.exists():
        raise RunStoreError(f"{target} already exists")
    manifest = RunManifest.model_validate_json((run_dir / MANIFEST_FILE).read_text("utf-8"))
    passages = _passages_of(manifest, corpus_dir)
    published = Published(run_dir.name, target)
    generations = []
    for generation in read_generations(run_dir / GENERATIONS_FILE):
        cleaned, copied = passages.clean(generation)
        generations.append(cleaned)
        if copied:
            published.cleaned.append(generation.item_id)
    target.mkdir(parents=True)
    for name in (MANIFEST_FILE, SCORES_FILE, LOG_FILE):
        if (run_dir / name).is_file():
            shutil.copyfile(run_dir / name, target / name)
    if published.cleaned:
        write_generations(target / GENERATIONS_FILE, generations)
    else:
        shutil.copyfile(run_dir / GENERATIONS_FILE, target / GENERATIONS_FILE)
    return published
