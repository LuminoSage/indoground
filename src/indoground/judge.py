"""LLM judge for `facts_supported` (SPEC 9).

For each gold key fact the judge returns `stated`, `entailed`, `missing` or `contradicted`, with
the answer span it relied on. The rubric is fixed in `prompts/judge.txt`. Every reply is cached in
`data/cache/judge.jsonl` by a hash of the full input (model, rubric, question, facts, answer), so a
rescore reuses verdicts instead of asking again. Tests use a fake model; the judge never runs in
CI.
"""

from __future__ import annotations

import json
from typing import Any

from pydantic import ValidationError

from indoground.llmcache import JsonlCache, cache_key
from indoground.models.base import ChatModel, ModelError
from indoground.prompting import PROMPTS_DIR
from indoground.schema import FactVerdict

# Pinned 2026-12-17 from the Models API (`ant models list`): SPEC 9's default judge.
JUDGE_MODEL = "claude-sonnet-5-5"
JUDGE_EFFORT = "medium"
JUDGE_MAX_TOKENS = 4096
JUDGE_TIMEOUT_S = 180.0

JUDGE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "facts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "fact": {"type": "string"},
                    "verdict": {
                        "type": "string",
                        "enum": ["stated", "entailed", "missing", "contradicted"],
                    },
                    "quote": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                },
                "required": ["fact", "verdict", "quote"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["facts"],
    "additionalProperties": False,
}


class JudgeError(RuntimeError):
    """The judge is off, failed, or replied with something that cannot be used."""


def judge_instructions() -> str:
    return (PROMPTS_DIR / "judge.txt").read_text(encoding="utf-8")


def judge_messages(question: str, key_facts: list[str], answer: str) -> list[dict[str, str]]:
    facts = "\n".join(f"{n}. {fact}" for n, fact in enumerate(key_facts, start=1))
    user = f"Question: {question}\n\nKey facts:\n{facts}\n\nAnswer:\n<answer>\n{answer}\n</answer>"
    return [
        {"role": "system", "content": judge_instructions()},
        {"role": "user", "content": user},
    ]


def parse_verdicts(data: dict[str, Any], key_facts: list[str]) -> list[FactVerdict]:
    """One verdict per key fact, in order. The gold fact text is kept even if the judge
    paraphrased it; a reply with the wrong number of entries is rejected."""
    entries = data.get("facts")
    if not isinstance(entries, list) or len(entries) != len(key_facts):
        got = len(entries) if isinstance(entries, list) else "no"
        raise JudgeError(f"judge returned {got} verdicts for {len(key_facts)} key facts")
    try:
        return [
            FactVerdict(fact=fact, verdict=entry["verdict"], quote=entry.get("quote"))
            for fact, entry in zip(key_facts, entries, strict=True)
        ]
    except (ValidationError, KeyError, TypeError) as exc:
        raise JudgeError(f"judge reply not usable: {exc}") from exc


class Judge:
    def __init__(
        self,
        model: ChatModel | None,
        *,
        cache: JsonlCache | None = None,
        timeout_s: float = JUDGE_TIMEOUT_S,
    ) -> None:
        self.model = model
        self.cache = cache
        self.timeout_s = timeout_s
        self.calls = 0
        self.cache_hits = 0
        self.failures = 0

    @property
    def enabled(self) -> bool:
        return self.model is not None

    @property
    def model_name(self) -> str | None:
        if self.model is None:
            return None
        return str(getattr(self.model, "model", self.model.system_id))

    def verdicts(self, question: str, key_facts: list[str], answer: str) -> list[FactVerdict]:
        if self.model is None:
            raise JudgeError("the judge is off (--no-llm)")
        if not key_facts:
            return []
        messages = judge_messages(question, key_facts, answer)
        key = cache_key("judge", self.model_name, JUDGE_SCHEMA, messages)
        data = self.cache.get(key) if self.cache is not None else None
        if data is not None:
            self.cache_hits += 1
            return parse_verdicts(data, key_facts)
        try:
            self.calls += 1
            result = self.model.chat(
                messages,
                temperature=0.0,
                max_tokens=JUDGE_MAX_TOKENS,
                seed=None,
                timeout_s=self.timeout_s,
            )
            data = json.loads(result.text)
            if not isinstance(data, dict):
                raise JudgeError("judge did not return a JSON object")
            verdicts = parse_verdicts(data, key_facts)
        except (ModelError, ValueError, JudgeError) as exc:
            self.failures += 1
            raise JudgeError(f"judge failed: {exc}") from exc
        if self.cache is not None:
            self.cache.put(key, data, model=self.model_name or "")
        return verdicts
