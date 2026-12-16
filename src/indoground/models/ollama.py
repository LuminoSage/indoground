"""Adapter for the native Ollama chat API.

`POST /api/chat` with `stream: false`. The native API is used rather than Ollama's
OpenAI-compatible endpoint because it accepts `num_ctx` per request, so the context window is
the same on every host. Request and response fields follow docs/api.md in the ollama/ollama
repository (checked 2026-12-17): options `num_ctx`, `temperature`, `seed`, `num_predict`;
response `message.content`, `prompt_eval_count`, `eval_count`, `done_reason`.
"""

from __future__ import annotations

import time
from typing import Any

import httpx

from indoground.models.base import ChatResult, ModelError, trim_text

RAW_KEYS = (
    "model",
    "created_at",
    "done_reason",
    "total_duration",
    "load_duration",
    "prompt_eval_count",
    "eval_count",
)


class OllamaModel:
    def __init__(
        self,
        system_id: str,
        base_url: str,
        model: str,
        context_tokens: int,
        client: httpx.Client | None = None,
    ) -> None:
        self.system_id = system_id
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.context_tokens = context_tokens
        self._client = client or httpx.Client()

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float,
        max_tokens: int,
        seed: int | None,
        timeout_s: float,
    ) -> ChatResult:
        options: dict[str, Any] = {
            "num_ctx": self.context_tokens,
            "temperature": temperature,
            "num_predict": max_tokens,
        }
        if seed is not None:
            options["seed"] = seed
        payload = {"model": self.model, "messages": messages, "stream": False, "options": options}

        started = time.perf_counter()
        try:
            response = self._client.post(
                f"{self.base_url}/api/chat", json=payload, timeout=timeout_s
            )
        except httpx.HTTPError as exc:
            raise ModelError(f"ollama request failed: {exc}") from exc
        latency_ms = round((time.perf_counter() - started) * 1000)
        if response.status_code >= 400:
            raise ModelError(f"ollama HTTP {response.status_code}: {trim_text(response.text)}")
        try:
            data = response.json()
            text = data["message"]["content"]
        except (ValueError, KeyError, TypeError) as exc:
            raise ModelError(
                f"ollama returned an unexpected body: {trim_text(response.text)}"
            ) from exc
        return ChatResult(
            text=text,
            tokens_in=data.get("prompt_eval_count"),
            tokens_out=data.get("eval_count"),
            latency_ms=latency_ms,
            raw={key: data.get(key) for key in RAW_KEYS if key in data},
        )
