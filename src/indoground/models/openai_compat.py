"""Adapter for OpenAI-compatible chat completion endpoints.

`POST {base_url}/v1/chat/completions` for llama-server, vLLM, NVIDIA NIM or any compatible host.
If the system config names `api_key_env`, the key is read from that environment variable and sent
as a bearer token; it is never logged or stored in run files.
"""

from __future__ import annotations

import os
import time
from collections.abc import Sequence
from typing import Any

import httpx

from indoground.models.base import ChatResult, ModelError, trim_text


class OpenAICompatModel:
    def __init__(
        self,
        system_id: str,
        base_url: str,
        model: str,
        api_key_env: str | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self.system_id = system_id
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key_env = api_key_env
        self._client = client or httpx.Client()

    def _headers(self) -> dict[str, str]:
        if not self.api_key_env:
            return {}
        key = os.environ.get(self.api_key_env)
        if not key:
            raise ModelError(f"environment variable {self.api_key_env} is not set")
        return {"Authorization": f"Bearer {key}"}

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float,
        max_tokens: int,
        seed: int | None,
        timeout_s: float,
        stop: Sequence[str] = (),
    ) -> ChatResult:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        }
        if seed is not None:
            payload["seed"] = seed
        if stop:
            payload["stop"] = list(stop)

        started = time.perf_counter()
        try:
            response = self._client.post(
                f"{self.base_url}/v1/chat/completions",
                json=payload,
                headers=self._headers(),
                timeout=timeout_s,
            )
        except httpx.HTTPError as exc:
            raise ModelError(f"request failed: {exc}") from exc
        latency_ms = round((time.perf_counter() - started) * 1000)
        if response.status_code >= 400:
            raise ModelError(f"HTTP {response.status_code}: {trim_text(response.text)}")
        try:
            data = response.json()
            choice = data["choices"][0]
            text = choice["message"]["content"] or ""
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ModelError(f"unexpected body: {trim_text(response.text)}") from exc
        usage = data.get("usage") or {}
        return ChatResult(
            text=text,
            tokens_in=usage.get("prompt_tokens"),
            tokens_out=usage.get("completion_tokens"),
            latency_ms=latency_ms,
            raw={
                "id": data.get("id"),
                "model": data.get("model"),
                "finish_reason": choice.get("finish_reason"),
                "usage": usage,
            },
        )
