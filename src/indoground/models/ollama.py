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

The same field says `TEMPLATE {{ .Prompt }}` when Ollama itself holds no chat template for a model.
Such a model is refused, because its turns would get the marks of another model family
(`<|im_start|>`). Measured with 0.40.22 on Gemma 3 270M: 29 prompt tokens instead of 15, and a
nonsense answer. That was so too for a file with a template inside: `template` shows that one, but
it is not used.

A model can get stuck on one word. Ollama then stops the answer after 100 repeats and, with
`stream: false`, returns HTTP 500 without the text ("token repeat limit reached", seen with 0.40.22
and in its llm/llama_server.go). With `stream: true` it sends the text as it is written, and the
error at the end. A stuck answer is what the model really says, so the request is sent once more as
a stream and the text up to the stop is kept, with `done_reason` set to `repeat_limit`.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Sequence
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
REPEAT_LIMIT_ERROR = "token repeat limit reached"
REPEAT_LIMIT = "repeat_limit"
_STOP = re.compile(r'^stop\s+"?(.*?)"?\s*$', re.MULTILINE)
_NO_TEMPLATE = re.compile(r"^TEMPLATE \{\{ \.Prompt \}\}\s*$", re.MULTILINE)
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
        self._stops: list[str] | None = None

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
        modelfile = str(shown.get("modelfile") or "")
        if _NO_TEMPLATE.search(modelfile):
            raise ModelError(
                f"Ollama has {self.model} without a chat template; name one under chat_template "
                "in its config and run scripts/pull_models.sh on it"
            )
        model_file = _MODEL_FILE.search(modelfile)
        return ServingInfo(
            server_version=f"ollama {version}" if version else None,
            model_file_sha256=model_file[1] if model_file else None,
        )

    def _own_stops(self) -> list[str]:
        """The stop texts of the model itself. A `stop` in the request takes their place, so they
        are sent along. `POST /api/show` lists them in `parameters`, one `stop "<text>"` a line."""
        if self._stops is None:
            shown = self._info("POST", "/api/show", json={"model": self.model})
            self._stops = _STOP.findall(str(shown.get("parameters") or ""))
        return self._stops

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
        options: dict[str, Any] = {
            "num_ctx": self.context_tokens,
            "temperature": temperature,
            "num_predict": max_tokens,
        }
        if seed is not None:
            options["seed"] = seed
        if stop:
            options["stop"] = [*self._own_stops(), *stop]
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
            if REPEAT_LIMIT_ERROR in response.text:
                return self._stream_until_stopped(payload, timeout_s)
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

    def _stream_until_stopped(self, payload: dict[str, Any], timeout_s: float) -> ChatResult:
        """The same request as a stream, to keep the text Ollama drops at its repeat limit."""
        parts: list[str] = []
        last: dict[str, Any] = {}
        started = time.perf_counter()
        try:
            with self._client.stream(
                "POST",
                f"{self.base_url}/api/chat",
                json=payload | {"stream": True},
                timeout=timeout_s,
            ) as response:
                for line in response.iter_lines():
                    if not line.strip():
                        continue
                    last = json.loads(line)
                    if "error" in last:
                        break
                    parts.append(last["message"]["content"])
        except httpx.HTTPError as exc:
            raise ModelError(f"ollama request failed: {exc}") from exc
        except (ValueError, KeyError, TypeError) as exc:
            raise ModelError("ollama streamed an unexpected body") from exc
        latency_ms = round((time.perf_counter() - started) * 1000)

        error = last.get("error")
        if error is not None:
            if REPEAT_LIMIT_ERROR not in str(error):
                raise ModelError(f"ollama stream: {trim_text(str(error))}")
            last = {"model": self.model, "done_reason": REPEAT_LIMIT}
        elif not last.get("done"):
            raise ModelError("ollama stream ended before the answer was finished")
        return ChatResult(
            text="".join(parts),
            tokens_in=last.get("prompt_eval_count"),
            tokens_out=last.get("eval_count"),
            latency_ms=latency_ms,
            raw={key: last.get(key) for key in RAW_KEYS if key in last},
        )
