"""ChatModel protocol and ChatResult (SPEC 6)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class ChatResult:
    text: str
    tokens_in: int | None
    tokens_out: int | None
    latency_ms: int
    raw: dict[str, Any] = field(default_factory=dict)  # provider response, trimmed


@dataclass(frozen=True)
class ServingInfo:
    """What is really being served, as reported by the model server. Recorded in the manifest."""

    server_version: str | None = None
    model_file_sha256: str | None = None


class ChatModel(Protocol):
    """An adapter may also offer `serving_info() -> ServingInfo`; the runner uses it if present."""

    system_id: str

    # The adapters of the tested models also take `stop`, texts that end the reply. It is passed
    # only when a layer setup asks for it, so all other calls stay the same.
    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float,
        max_tokens: int,
        seed: int | None,
        timeout_s: float,
    ) -> ChatResult: ...


class ModelError(RuntimeError):
    """A failed model call. The runner records it on the generation and retries."""


def trim_text(text: str, limit: int = 300) -> str:
    return text if len(text) <= limit else text[:limit] + "..."
