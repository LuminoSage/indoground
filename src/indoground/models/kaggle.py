"""Adapter for the model proxy inside a Kaggle benchmark task notebook.

Used only by the extractor and the judge (SPEC 9), as another way to reach the same pinned models.
Kaggle gives every account a free AI quota ($10 a day and $100 a month, checked 2026-12-28) and sets
`MODEL_PROXY_URL` and `MODEL_PROXY_API_KEY` in notebooks made at kaggle.com/benchmarks/tasks/new.
Other notebooks, and computers outside Kaggle, do not have them.

Checked against the live proxy on 2026-12-28, and against the source of Kaggle's own client
(github.com/Kaggle/kaggle-benchmarks, `actors/proxy_openai.py` and `kaggle/model_proxy.py`):

- `POST {proxy}/openapi/chat/completions` takes the OpenAI chat format, system messages included.
- `response_format` with a strict JSON schema works, nested objects too.
- `reasoning_effort` accepts the effort levels; an unknown level is an HTTP 400.
- `usage.cost` gives the price in billionths of a dollar, which is what counts against the quota.

As in the Anthropic adapter, `temperature` and `seed` are not sent, a reply that was cut off or
declined is a ModelError, and `SpendGuard` limits the calls.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from typing import Any

import httpx

from indoground.models.anthropic import SpendGuard
from indoground.models.base import ChatResult, ModelError, trim_text

URL_VARIABLE = "MODEL_PROXY_URL"
KEY_VARIABLE = "MODEL_PROXY_API_KEY"

# Our model names -> the names in Kaggle's `LLMS_AVAILABLE` list, read on 2026-12-28.
KAGGLE_NAMES = {
    "claude-sonnet-5-5": "anthropic/claude-sonnet-5-5@default",
    "claude-haiku-5-5": "anthropic/claude-haiku-5-5",
}
RETRY_STATUS = frozenset({408, 409, 429})


def missing_variables() -> list[str]:
    return [name for name in (URL_VARIABLE, KEY_VARIABLE) if not os.environ.get(name)]


def _proxy_url() -> str:
    base = os.environ.get(URL_VARIABLE, "").rstrip("/")
    for suffix in ("/openapi", "/genai"):
        base = base.removesuffix(suffix)
    return f"{base}/openapi/chat/completions"


class KaggleModel:
    """`model` keeps our own name for the model, so a verdict cached here is found again by the
    Anthropic adapter: same model, same prompt, same schema."""

    def __init__(
        self,
        system_id: str,
        model: str,
        *,
        client: httpx.Client | None = None,
        guard: SpendGuard | None = None,
        max_retries: int = 2,
        effort: str | None = None,
        output_schema: dict[str, Any] | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if model not in KAGGLE_NAMES and "/" not in model:
            known = ", ".join(KAGGLE_NAMES)
            raise ValueError(
                f"no Kaggle name known for {model}; use {known}, or a full vendor/model name"
            )
        self.system_id = system_id
        self.model = model
        self.kaggle_name = KAGGLE_NAMES.get(model, model)
        self.guard = guard or SpendGuard()
        self.effort = effort
        self.output_schema = output_schema
        self.cost_usd = 0.0
        self._client = client or httpx.Client()
        self._max_retries = max_retries
        self._sleep = sleep

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float,
        max_tokens: int,
        seed: int | None,
        timeout_s: float,
    ) -> ChatResult:
        del temperature, seed  # not sent; see the module docstring
        if missing := missing_variables():
            raise ModelError(f"{' and '.join(missing)} not set: not a Kaggle benchmark notebook")
        self.guard.check()

        payload: dict[str, Any] = {
            "model": self.kaggle_name,
            "messages": messages,
            "max_tokens": max_tokens,
        }
        if self.effort:
            payload["reasoning_effort"] = self.effort
        if self.output_schema is not None:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "reply", "strict": True, "schema": self.output_schema},
            }

        started = time.perf_counter()
        response = self._post(payload, timeout_s)
        latency_ms = round((time.perf_counter() - started) * 1000)
        try:
            data = response.json()
            choice = data["choices"][0]
            message = choice["message"]
            text = message.get("content") or ""
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            raise ModelError(f"unexpected body: {trim_text(response.text)}") from exc

        usage = data.get("usage") or {}
        self.guard.record(usage.get("prompt_tokens"))
        self.cost_usd += sum(v or 0 for v in (usage.get("cost") or {}).values()) / 1e9
        finish_reason = choice.get("finish_reason")
        if message.get("refusal") or finish_reason == "content_filter":
            raise ModelError(f"model declined the request ({finish_reason})")
        if finish_reason == "length" and self.output_schema is not None:
            raise ModelError(f"output cut off at max_tokens ({max_tokens}); JSON is incomplete")
        return ChatResult(
            text=text,
            tokens_in=usage.get("prompt_tokens"),
            tokens_out=usage.get("completion_tokens"),
            latency_ms=latency_ms,
            raw={
                "id": data.get("id"),
                "model": data.get("model"),
                "finish_reason": finish_reason,
                "usage": usage,
            },
        )

    def _post(self, payload: dict[str, Any], timeout_s: float) -> httpx.Response:
        """Retries what can pass by itself: lost connections, rate limits and server errors."""
        headers = {"Authorization": f"Bearer {os.environ[KEY_VARIABLE]}"}
        error = ""
        for attempt in range(self._max_retries + 1):
            if attempt:
                self._sleep(2.0**attempt)
            try:
                response = self._client.post(
                    _proxy_url(), json=payload, headers=headers, timeout=timeout_s
                )
            except httpx.HTTPError as exc:
                error = f"connection error: {type(exc).__name__}"
                continue
            if response.status_code < 400:
                return response
            error = f"Kaggle proxy HTTP {response.status_code}: {trim_text(response.text)}"
            if response.status_code not in RETRY_STATUS and response.status_code < 500:
                break
        raise ModelError(error)
