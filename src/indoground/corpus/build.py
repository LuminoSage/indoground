"""Build the passages from the saved documents, frozen on the snapshot date (SPEC 12).

    data/corpus/raw/            saved documents (`corpus fetch`, or a person)
    data/corpus/chunks.jsonl    passages
    data/corpus/snapshot.json   what the passages were built from
    data/corpus/index/          vectors

All of it is gitignored: only the source list and the code are published.
"""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass, field
from importlib.metadata import version
from pathlib import Path
from typing import Any

from indoground.corpus.chunk import Chunk, ChunkSettings, chunk_source
from indoground.corpus.extract import ExtractError, extract
from indoground.corpus.fetch import RawStoreError, find_raw
from indoground.corpus.index import RetrievalConfig
from indoground.corpus.sources import CorpusConfig
from indoground.io import read_jsonl, sha256_file, write_jsonl

RAW = "raw"
CHUNKS_FILE = "chunks.jsonl"
SNAPSHOT_FILE = "snapshot.json"
VECTORS_FILE = Path("index") / "vectors.npz"
# Shorter than this is usually a page that shows its content only in a browser.
THIN_WORDS = 60


@dataclass
class BuildResult:
    chunks: list[Chunk] = field(default_factory=list)
    documents: dict[str, dict[str, Any]] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)

    @property
    def thin(self) -> list[str]:
        return [name for name, info in self.documents.items() if info["words"] < THIN_WORDS]


def build_chunks(config: CorpusConfig, raw_dir: Path, settings: ChunkSettings) -> BuildResult:
    result = BuildResult()
    for source in config.sources:
        try:
            raw = find_raw(raw_dir, source.id)
            if raw is None:
                result.missing.append(source.id)
                continue
            if raw.saved_on > config.snapshot:
                raise ExtractError(
                    f"saved on {raw.saved_on}, after the snapshot {config.snapshot}; "
                    "move `snapshot` in configs/corpus.yaml"
                )
            blocks = extract(raw.path.read_bytes(), raw.type, source.selector, source.reader)
        except (ExtractError, RawStoreError) as exc:
            result.failed[source.id] = str(exc)
            continue
        chunks = chunk_source(source, blocks, settings)
        if not chunks:
            result.failed[source.id] = "no text on the page; save it from a browser"
            continue
        result.chunks += chunks
        result.documents[source.id] = {
            "sha256": raw.sha256,
            "saved_on": raw.saved_on.isoformat(),
            "words": sum(len(block.text.split()) for block in blocks),
            "chunks": len(chunks),
        }
    return result


def write_corpus(
    corpus_dir: Path,
    config: CorpusConfig,
    config_file: Path,
    retrieval: RetrievalConfig,
    result: BuildResult,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    chunks_file = corpus_dir / CHUNKS_FILE
    write_jsonl(chunks_file, (chunk.model_dump(mode="json") for chunk in result.chunks))
    now = now or dt.datetime.now(dt.UTC).replace(microsecond=0)
    snapshot = {
        "snapshot": config.snapshot.isoformat(),
        "built_at": now.isoformat(),
        "corpus_config_sha256": sha256_file(config_file),
        "passages": retrieval.passages.model_dump(),
        "chunks": len(result.chunks),
        "chunks_sha256": sha256_file(chunks_file),
        "extractors": {name: version(name) for name in ("pypdf", "beautifulsoup4")},
        "documents": result.documents,
        "missing": result.missing,
        "failed": result.failed,
    }
    (corpus_dir / SNAPSHOT_FILE).write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    return snapshot


class CorpusNotBuilt(FileNotFoundError):
    pass


def read_chunks(corpus_dir: Path) -> list[Chunk]:
    path = corpus_dir / CHUNKS_FILE
    if not path.is_file():
        raise CorpusNotBuilt(f"{path} is missing; run `indoground corpus build`")
    return [Chunk.model_validate(record) for record in read_jsonl(path)]
