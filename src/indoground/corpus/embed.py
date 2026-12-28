"""Dense vectors from `bge-m3` through Ollama, and the file that stores them.

The model needs more memory than a small laptop has, so vectors are made where the benchmark models
run (`notebooks/kaggle_index.ipynb`) and copied back. Questions can be embedded there too; a search
for one of them then works without the model.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import httpx
import numpy as np
from pydantic import BaseModel, ConfigDict, Field

EMBED_TIMEOUT_S = 600.0


class EmbedError(RuntimeError):
    pass


class EmbedderSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: str = Field(min_length=1)
    model_file_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    base_url: str
    context_tokens: int = Field(default=8192, gt=0)
    batch: int = Field(default=16, gt=0)


class Embedder(Protocol):
    model_id: str

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        """One unit-length row per text."""
        ...


def unit_rows(vectors: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    if vectors.size and (not np.isfinite(vectors).all() or (norms == 0).any()):
        raise EmbedError("the embedder returned an empty or invalid vector")
    return (vectors / norms).astype(np.float32) if vectors.size else vectors.astype(np.float32)


@dataclass
class OllamaEmbedder:
    settings: EmbedderSettings
    client: httpx.Client

    @classmethod
    def create(cls, settings: EmbedderSettings) -> OllamaEmbedder:
        client = httpx.Client(base_url=settings.base_url, timeout=EMBED_TIMEOUT_S)
        return cls(settings, client)

    @property
    def model_id(self) -> str:
        return f"{self.settings.model}@{self.settings.model_file_sha256[:12]}"

    def check_model(self) -> None:
        """The served file must be the pinned one: other weights give incomparable vectors."""
        try:
            response = self.client.post("/api/show", json={"model": self.settings.model})
        except httpx.HTTPError as exc:
            raise EmbedError(f"Ollama does not answer ({type(exc).__name__})") from exc
        if response.status_code != 200:
            raise EmbedError(f"Ollama has no model {self.settings.model}")
        if self.settings.model_file_sha256 not in response.json().get("modelfile", ""):
            raise EmbedError(f"{self.settings.model} is not the pinned file")

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        rows: list[list[float]] = []
        size = self.settings.batch
        for start in range(0, len(texts), size):
            batch = list(texts[start : start + size])
            body = {
                "model": self.settings.model,
                "input": batch,
                "truncate": False,
                "options": {"num_ctx": self.settings.context_tokens},
            }
            try:
                response = self.client.post("/api/embed", json=body)
                response.raise_for_status()
                vectors = response.json()["embeddings"]
            except (httpx.HTTPError, KeyError, ValueError) as exc:
                raise EmbedError(f"embedding failed: {type(exc).__name__}: {exc}") from exc
            if len(vectors) != len(batch):
                raise EmbedError(f"asked for {len(batch)} vectors, got {len(vectors)}")
            rows += vectors
        return unit_rows(np.asarray(rows, dtype=np.float64).reshape(len(rows), -1))


def text_key(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass
class VectorStore:
    """Vectors by text hash, in one `.npz` file next to the model that made them."""

    model_id: str
    vectors: dict[str, np.ndarray]

    @classmethod
    def load(cls, path: Path) -> VectorStore | None:
        if not path.is_file():
            return None
        try:
            with np.load(path, allow_pickle=False) as data:
                keys, vectors = data["keys"].tolist(), data["vectors"]
                model_id = str(json.loads(str(data["meta"]))["model_id"])
        except (OSError, KeyError, ValueError) as exc:
            raise EmbedError(f"{path.name} is not a vector file: {exc}") from exc
        return cls(model_id, dict(zip(keys, vectors, strict=True)))

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        keys = sorted(self.vectors)
        rows = np.stack([self.vectors[key] for key in keys]) if keys else np.zeros((0, 0))
        np.savez_compressed(
            path,
            keys=np.array(keys, dtype="U64"),
            vectors=rows.astype(np.float32),
            meta=np.array(json.dumps({"model_id": self.model_id})),
        )

    def missing(self, texts: Sequence[str]) -> list[str]:
        return [t for t in dict.fromkeys(texts) if text_key(t) not in self.vectors]

    def get(self, text: str) -> np.ndarray | None:
        return self.vectors.get(text_key(text))

    def fill(
        self,
        texts: Sequence[str],
        embedder: Embedder,
        batch: int = 16,
        on_batch: Callable[[int, int], None] = lambda done, total: None,
    ) -> int:
        """Embed what is not stored yet."""
        if embedder.model_id != self.model_id:
            raise EmbedError(f"stored vectors are from {self.model_id}, not {embedder.model_id}")
        todo = self.missing(texts)
        for start in range(0, len(todo), batch):
            part = todo[start : start + batch]
            for text, vector in zip(part, embedder.embed(part), strict=True):
                self.vectors[text_key(text)] = vector
            on_batch(min(start + batch, len(todo)), len(todo))
        return len(todo)
