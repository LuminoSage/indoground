"""Prompt builder for closed, context and layer mode (SPEC 5, 11).

The baseline prompt stays neutral: apart from the server time and the channel line it gives no
hints about time zones, periods, citations or LaTeX, so the benchmark measures the model the way
an app would use it. The layer prompt adds tool results, sources and rules.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from collections.abc import Sequence
from functools import cache
from pathlib import Path
from typing import Any, Protocol

from indoground.schema import ContextDoc

PROMPTS_DIR = Path(__file__).parent / "prompts"

NOW_LINE = "Waktu server saat ini (UTC): {now_utc}."
CHANNEL_LINES = {
    "plain_text": (
        "Jawabanmu akan ditampilkan sebagai teks biasa di WhatsApp. "
        "Markdown dan LaTeX tidak akan dirender."
    ),
    "web": "Jawabanmu akan ditampilkan di aplikasi web yang mendukung Markdown.",
}
PROMPT_MODES = ("closed", "context")
_TAG = re.compile(r"\[(\w+)\] ")


class Asked(Protocol):
    """What a prompt is built from. An item has more (gold, checks); prompts never read it."""

    @property
    def id(self) -> str: ...
    @property
    def question(self) -> str: ...
    @property
    def channel(self) -> str: ...
    @property
    def now_utc(self) -> dt.datetime | None: ...
    @property
    def context_docs(self) -> Sequence[ContextDoc]: ...


@cache
def _template(name: str) -> str:
    return (PROMPTS_DIR / f"{name}.txt").read_text(encoding="utf-8")


def _render_closed(**fields: str) -> str:
    """Fill the closed template, dropping a line an unset placeholder (`now_line`) left empty."""
    lines = _template("closed").format(**fields).splitlines()
    return "\n".join(line for line in lines if line.strip())


def _render_context(documents: str) -> str:
    # Documents keep their own blank lines; only the template's final newline is removed.
    return _template("context").format(documents=documents).rstrip("\n")


def _documents(item: Asked) -> str:
    blocks = []
    for number, doc in enumerate(item.context_docs, start=1):
        source = f"{doc.publisher}, {doc.published.isoformat()}" if doc.published else doc.publisher
        blocks.append(f"[{number}] {doc.title} ({source})\n{doc.text}")
    return "\n\n".join(blocks)


def _now_line(item: Asked) -> str:
    if item.now_utc is None:
        return ""
    return NOW_LINE.format(now_utc=item.now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"))


def system_text(item: Asked, mode: str) -> str:
    if mode not in PROMPT_MODES:
        raise ValueError(f"no prompt template for mode {mode!r}")
    text = _render_closed(now_line=_now_line(item), channel_line=CHANNEL_LINES[item.channel])
    if mode == "context":
        if not item.context_docs:
            raise ValueError(f"{item.id}: context mode needs context docs")
        text += "\n\n" + _render_context(_documents(item))
    return text


def layer_system_text(
    item: Asked,
    *,
    clock: Sequence[str] = (),
    calculation: Sequence[str] = (),
    sources: Sequence[str] | None = None,
    gap: Sequence[str] = (),
    unsettled: bool = False,
) -> str:
    """The layer prompt. Lines tagged `[clock]`, `[sources]`, ... stay only when that part exists;
    `sources=[]` means the search ran and found nothing. `gap` is what the reports do say when they
    do not give the figure; `unsettled` asks the model to work out a figure from the reports."""
    tags = {"now"} if item.now_utc is not None and not clock else set()
    tags |= {"clock"} if clock else set()
    tags |= {"calculation"} if calculation else set()
    tags |= {"sources" if sources else "nothing"} if sources is not None else set()
    if sources:
        tags |= {"gap"} if gap else {"open"} if unsettled else {"plain"}
    lines = []
    for line in _template("layer").splitlines():
        tag = _TAG.match(line)
        if tag and tag[1] not in tags:
            continue
        lines.append(line[tag.end() :] if tag else line)
    # Empty blocks leave blank lines; close them before the passages, which keep their own, go in.
    template = re.sub(r"\n{3,}", "\n\n", "\n".join(lines))
    return template.format(
        now_line=_now_line(item),
        channel_line=CHANNEL_LINES[item.channel],
        clock="\n".join(clock),
        calculation="\n".join(calculation),
        gap="\n".join(gap),
        sources="\n\n".join(sources or ()),
    ).strip()


def chat_messages(system: str, question: str, system_role: str) -> list[dict[str, str]]:
    """`merge` (Gemma family) puts the system text in the user turn."""
    if system_role == "merge":
        return [{"role": "user", "content": f"{system}\n\n{question}"}]
    if system_role == "native":
        return [{"role": "system", "content": system}, {"role": "user", "content": question}]
    raise ValueError(f"unknown system_role {system_role!r}")


def build_messages(item: Asked, mode: str, system_role: str) -> list[dict[str, str]]:
    """Chat messages for one item in closed or context mode."""
    return chat_messages(system_text(item, mode), item.question, system_role)


def prompt_hash(messages: list[dict[str, Any]], settings: dict[str, Any]) -> str:
    """sha256 of the canonical JSON of the messages plus the generation settings."""
    canonical = json.dumps(
        {"messages": messages, "settings": settings},
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
