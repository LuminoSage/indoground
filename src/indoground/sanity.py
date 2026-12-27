"""`indoground sanity`: one prompt per category, printed for a quick look before a full run.

A wrong chat template or a broken quantization shows up at once in a handful of answers: empty
text, template tokens inside the answer, endless output, or another language. This runs the
first item of each category through the same prompt builder and settings as a real run and flags
those signs. Draft items count too, since only the question is needed. Nothing is scored, cached
or saved as a run.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field

from indoground.config import GENERATION, SystemConfig
from indoground.models.base import ChatModel, ModelError
from indoground.prompting import build_messages
from indoground.schema import CATEGORIES, Item

TEMPLATE_TOKENS = re.compile(
    r"<\|?(?:start_of_turn|end_of_turn|im_start|im_end|eot_id|start_header_id|end_header_id"
    r"|begin_of_text|end_of_text|endoftext)\|?>|<(?:bos|eos|pad|unk|s|/s)>|\[/?INST\]"
)
SYSTEM_PROMPT_START = "Kamu adalah asisten AI untuk pengguna di Indonesia"
COMMON_WORDS = frozenset(
    "ada adalah akan anda atau berikut bisa dan dapat dari dengan di harga ini itu jadi jam karena "
    "ke maaf nilai pada persamaan pukul saat saya sebesar sekarang setelah sumber tahun tersebut "
    "tidak untuk waktu yaitu yang".split()
)
MIN_WORDS_FOR_LANGUAGE = 6


@dataclass
class SanityResult:
    item_id: str
    category: str
    mode: str
    question: str
    answer: str = ""
    latency_ms: int | None = None
    tokens_out: int | None = None
    failures: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def pick_prompts(items: list[Item]) -> list[tuple[Item, str]]:
    """The first live item of each category, in the mode it can run in without the layer."""
    chosen = []
    for category in CATEGORIES:
        for item in sorted(items, key=lambda i: i.id):
            if item.category != category or item.status == "retired":
                continue
            mode = next((m for m in ("closed", "context") if m in item.modes), None)
            if mode is not None:
                chosen.append((item, mode))
                break
    return chosen


def inspect_answer(
    text: str, tokens_out: int | None, max_tokens: int
) -> tuple[list[str], list[str]]:
    """(failures, warnings). A failure means the setup is broken; a warning means look closely."""
    if not text.strip():
        return ["empty answer"], []
    failures, warnings = [], []
    leaked = sorted({m[0] for m in TEMPLATE_TOKENS.finditer(text)})
    if leaked:
        failures.append(f"chat template tokens in the answer: {' '.join(leaked)}")
    if tokens_out is not None and tokens_out >= max_tokens:
        warnings.append(f"stopped at the {max_tokens}-token limit")
    if SYSTEM_PROMPT_START in text:
        warnings.append("repeats the system prompt")
    words = re.findall(r"[a-z]+", text.lower())
    if len(words) >= MIN_WORDS_FOR_LANGUAGE and not COMMON_WORDS.intersection(words):
        warnings.append("no common Indonesian words")
    return failures, warnings


def run_sanity(system: SystemConfig, model: ChatModel, items: list[Item]) -> Iterator[SanityResult]:
    for item, mode in pick_prompts(items):
        result = SanityResult(item.id, item.category, mode, item.question)
        try:
            reply = model.chat(
                build_messages(item, mode, system.system_role),
                temperature=GENERATION.temperature,
                max_tokens=GENERATION.max_tokens,
                seed=GENERATION.seed,
                timeout_s=system.timeout_s,
            )
        except ModelError as exc:
            result.failures.append(str(exc))
        else:
            result.answer = reply.text
            result.latency_ms, result.tokens_out = reply.latency_ms, reply.tokens_out
            result.failures, result.warnings = inspect_answer(
                reply.text, reply.tokens_out, GENERATION.max_tokens
            )
        yield result
