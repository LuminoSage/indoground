"""Adapter for the native Ollama chat API.

`POST /api/chat` with `stream: false`. The native API is used rather than Ollama's
OpenAI-compatible endpoint because it accepts `num_ctx` per request, so the context window is
the same on every host. Request and response fields follow docs/api.md in the ollama/ollama
repository (checked 2026-12-17): options `num_ctx`, `temperature`, `seed`, `num_predict`;
response `message.content`, `prompt_eval_count`, `eval_count`, `done_reason`.

`serving_info` reads the server version (`GET /api/version`) and the sha256 of the model file.
Ollama stores each file under its own sha256, and the `modelfile` field of `POST /api/show` names
it (`FROM .../blobs/sha256-<hex>`); checked against Ollama 0.40.22, where the name equals the
file's hash.
"""

from __future__ import annotations

import re
import time
from typing import Any

import httpx

from indoground.models.base import ChatResult, ModelError, ServingInfo, trim_text

RAW_KEYS = (
    "model",
    "created_at",
    "done_reason",
    "total_duration",
    "load_duration",
    "prompt_eval_count",
    "eval_count",
)
INFO_TIMEOUT_S = 30.0
_MODEL_FILE = re.compile(r"^FROM\s+.*sha256-([0-9a-f]{64})\s*$", re.MULTILINE)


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

    def _info(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        try:
            response = self._client.request(method, url, timeout=INFO_TIMEOUT_S, **kwargs)
        except httpx.HTTPError as exc:
            raise ModelError(f"cannot reach Ollama at {self.base_url}: {exc}") from exc
        if response.status_code == 404:
            raise ModelError(f"Ollama has no model {self.model}; run: ollama pull {self.model}")
        if response.status_code >= 400:
            raise ModelError(f"ollama HTTP {response.status_code}: {trim_text(response.text)}")
        try:
            data = response.json()
        except ValueError as exc:
            raise ModelError(f"ollama {path} did not return JSON") from exc
        if not isinstance(data, dict):
            raise ModelError(f"ollama {path} returned an unexpected body")
        return data

    def serving_info(self) -> ServingInfo:
        version = self._info("GET", "/api/version").get("version")
        shown = self._info("POST", "/api/show", json={"model": self.model})
        model_file = _MODEL_FILE.search(str(shown.get("modelfile") or ""))
        return ServingInfo(
            server_version=f"ollama {version}" if version else None,
            model_file_sha256=model_file[1] if model_file else None,
        )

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
