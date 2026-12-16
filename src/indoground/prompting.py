"""Prompt builder for closed and context mode (SPEC 5).

The baseline prompt stays neutral: apart from the server time and the channel line it gives no
hints about time zones, periods, citations or LaTeX, so the benchmark measures the model the way
an app would use it.
"""

from __future__ import annotations

import hashlib
import json
from functools import cache
from pathlib import Path
from typing import Any

from indoground.schema import Item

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


def _documents(item: Item) -> str:
    blocks = []
    for number, doc in enumerate(item.context_docs, start=1):
        source = f"{doc.publisher}, {doc.published.isoformat()}" if doc.published else doc.publisher
        blocks.append(f"[{number}] {doc.title} ({source})\n{doc.text}")
    return "\n\n".join(blocks)


def system_text(item: Item, mode: str) -> str:
    if mode not in PROMPT_MODES:
        raise ValueError(f"no prompt template for mode {mode!r}")
    now_line = ""
    if item.now_utc is not None:
        now_line = NOW_LINE.format(now_utc=item.now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"))
    text = _render_closed(now_line=now_line, channel_line=CHANNEL_LINES[item.channel])
    if mode == "context":
        if not item.context_docs:
            raise ValueError(f"{item.id}: context mode needs context docs")
        text += "\n\n" + _render_context(_documents(item))
    return text


def build_messages(item: Item, mode: str, system_role: str) -> list[dict[str, str]]:
    """Chat messages for one item. `merge` (Gemma family) puts the system text in the user turn."""
    system = system_text(item, mode)
    if system_role == "merge":
        return [{"role": "user", "content": f"{system}\n\n{item.question}"}]
    if system_role == "native":
        return [
            {"role": "system", "content": system},
            {"role": "user", "content": item.question},
        ]
    raise ValueError(f"unknown system_role {system_role!r}")


def prompt_hash(messages: list[dict[str, Any]], settings: dict[str, Any]) -> str:
    """sha256 of the canonical JSON of the messages plus the generation settings."""
    canonical = json.dumps(
        {"messages": messages, "settings": settings},
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
