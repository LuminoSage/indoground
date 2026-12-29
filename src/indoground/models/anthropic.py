"""Adapter used only by the extractor and the judge (SPEC 9).

Uses the official `anthropic` SDK. Notes pinned from the SDK documentation (checked 2026-12-17):

- `temperature` and `seed` are accepted by the ChatModel interface but not sent. Current models
  on the Messages API reject non-default sampling parameters, and the API has no seed. The extractor
  and judge get their consistency from fixed prompts, structured output and caching by input hash.
- Retries with backoff come from the SDK itself (`max_retries`, default 2), not a loop here.
- A refusal (`stop_reason == "refusal"`) is raised as a ModelError rather than returned as text.
  No server-side fallback model is requested: every verdict must come from the pinned model.
- `output_schema` turns on JSON outputs (`output_config.format` with `type: json_schema`); the
  first text block is then valid JSON. Supported schema subset: objects need
  `additionalProperties: false`; `anyOf`, `enum` and `null` are fine; no numeric or length limits.
  An answer cut off at `max_tokens` is raised as a ModelError, since its JSON is incomplete.
- `SpendGuard` stops a run once a call or input-token limit is reached (`--max-calls`,
  `--max-input-tokens` on the commands that use the judge).
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from indoground.models.base import ChatResult, ModelError


class SpendLimitReached(RuntimeError):
    """Raised before a call when a spend limit has been reached. Stops the run; not retried."""


@dataclass
class SpendGuard:
    max_calls: int | None = None
    max_input_tokens: int | None = None
    calls: int = 0
    input_tokens: int = 0

    def check(self) -> None:
        if self.max_calls is not None and self.calls >= self.max_calls:
            raise SpendLimitReached(f"call limit reached ({self.calls} of {self.max_calls})")
        if self.max_input_tokens is not None and self.input_tokens >= self.max_input_tokens:
            raise SpendLimitReached(
                f"input token limit reached ({self.input_tokens} of {self.max_input_tokens})"
            )

    def record(self, input_tokens: int | None) -> None:
        self.calls += 1
        self.input_tokens += input_tokens or 0


class AnthropicModel:
    def __init__(
        self,
        system_id: str,
        model: str,
        *,
        client: Any | None = None,
        guard: SpendGuard | None = None,
        max_retries: int = 2,
        effort: str | None = None,
        output_schema: dict[str, Any] | None = None,
    ) -> None:
        self.system_id = system_id
        self.model = model
        self.guard = guard or SpendGuard()
        self.effort = effort
        self.output_schema = output_schema
        self._max_retries = max_retries
        self._client = client

    @property
    def client(self) -> Any:
        if self._client is None:
            # Credentials resolve from the environment (ANTHROPIC_API_KEY or an `ant auth login`
            # profile); nothing is read or stored here.
            import anthropic  # takes seconds to load, and most commands never call it

            self._client = anthropic.Anthropic(max_retries=self._max_retries)
        return self._client

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        temperature: float,
        max_tokens: int,
        seed: int | None,
        timeout_s: float,
    ) -> ChatResult:
        import anthropic

        del temperature, seed  # not sent; see the module docstring
        self.guard.check()

        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        conversation = [m for m in messages if m["role"] != "system"]
        request: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens,
            "messages": conversation,
        }
        if system:
            request["system"] = system
        output_config: dict[str, Any] = {}
        if self.effort:
            output_config["effort"] = self.effort
        if self.output_schema is not None:
            output_config["format"] = {"type": "json_schema", "schema": self.output_schema}
        if output_config:
            request["output_config"] = output_config

        started = time.perf_counter()
        try:
            response = self.client.with_options(timeout=timeout_s).messages.create(**request)
        except anthropic.RateLimitError as exc:
            raise ModelError(f"rate limited after SDK retries: {exc.message}") from exc
        except anthropic.APIStatusError as exc:
            raise ModelError(f"API error {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise ModelError(f"connection error: {exc}") from exc
        latency_ms = round((time.perf_counter() - started) * 1000)

        usage = response.usage
        self.guard.record(usage.input_tokens)
        raw = {
            "id": response.id,
            "model": response.model,
            "stop_reason": response.stop_reason,
            "usage": {"input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens},
        }
        if response.stop_reason == "refusal":
            details = getattr(response, "stop_details", None)
            category = getattr(details, "category", None) if details else None
            raise ModelError(f"model declined the request (category: {category})")
        if response.stop_reason == "max_tokens" and self.output_schema is not None:
            raise ModelError(f"output cut off at max_tokens ({max_tokens}); JSON is incomplete")
        text = "".join(block.text for block in response.content if block.type == "text")
        return ChatResult(
            text=text,
            tokens_in=usage.input_tokens,
            tokens_out=usage.output_tokens,
            latency_ms=latency_ms,
            raw=raw,
        )
