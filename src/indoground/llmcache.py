"""Append-only JSONL cache for extractor and judge calls, keyed by a hash of the full input.

Each line is `{"key": ..., "model": ..., "value": {...}}`. A model output is stored once and read
back on every later scoring run, so rescoring never pays twice and never changes a verdict.
"""

from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path
from typing import Any

from indoground.io import dumps_line, iter_jsonl


def cache_key(*parts: Any) -> str:
    canonical = json.dumps(parts, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class JsonlCache:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._entries: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()
        if path.is_file():
            for record in iter_jsonl(path):
                self._entries[record.data["key"]] = record.data["value"]

    def get(self, key: str) -> dict[str, Any] | None:
        return self._entries.get(key)

    def put(self, key: str, value: dict[str, Any], model: str) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(dumps_line({"key": key, "model": model, "value": value}) + "\n")
            self._entries[key] = value

    def __len__(self) -> int:
        return len(self._entries)
