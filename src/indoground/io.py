"""JSONL reading and writing with stable key order, and file hashing.

Items are written in schema field order, one object per line, UTF-8, LF line endings, sorted by id.
`json.dumps` uses its default separators and keeps non-ASCII text as is, so a file that was written
by this module reads back and writes out byte for byte the same.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from indoground.schema import Item


@dataclass(frozen=True)
class JsonlRecord:
    path: Path
    line: int
    data: dict[str, Any]


class JsonlError(ValueError):
    def __init__(self, path: Path, line: int, message: str) -> None:
        super().__init__(f"{path}:{line}: {message}")
        self.path = path
        self.line = line


def iter_jsonl(path: Path) -> Iterator[JsonlRecord]:
    """Yield each non-blank line of a JSONL file as a dict, with its line number."""
    with path.open(encoding="utf-8") as handle:
        for number, raw in enumerate(handle, start=1):
            if not raw.strip():
                continue
            try:
                data = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise JsonlError(path, number, f"invalid JSON: {exc.msg}") from exc
            if not isinstance(data, dict):
                raise JsonlError(path, number, "each line must be a JSON object")
            yield JsonlRecord(path=path, line=number, data=data)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [record.data for record in iter_jsonl(path)]


def dumps_line(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False)


def write_jsonl(path: Path, records: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for record in records:
            handle.write(dumps_line(record) + "\n")


def item_to_dict(item: Item) -> dict[str, Any]:
    return item.model_dump(mode="json")


def read_items(path: Path) -> list[Item]:
    """Parse every line of an items file. Raises on the first invalid line."""
    items = []
    for record in iter_jsonl(path):
        try:
            items.append(Item.model_validate(record.data))
        except ValueError as exc:
            raise JsonlError(record.path, record.line, str(exc)) from exc
    return items


def write_items(path: Path, items: Iterable[Item]) -> None:
    ordered = sorted(items, key=lambda item: item.id)
    write_jsonl(path, (item_to_dict(item) for item in ordered))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()
