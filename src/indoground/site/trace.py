"""The layer trace of one answer, shortened to the steps a reader wants to see (SPEC 13).

The full trace stays in `results/`. The prompt is left out: it repeats the question and the tool
results, and the text of library documents is not stored there anyway (SPEC 12).
"""

from __future__ import annotations

from typing import Any

from indoground.site.words import INTENT_NAMES

Step = dict[str, Any]


def _document(entry: dict[str, Any]) -> dict[str, Any]:
    return {key: entry[key] for key in ("number", "publisher", "published", "url")}


def _draft(number: int, attempt: dict[str, Any]) -> Step:
    rejected = [d["sentence"] for d in attempt["decisions"] if not d["supported"]]
    return {
        "kind": "sent_back",
        "number": number,
        "text": attempt["output"],
        "problems": attempt["problems"],
        "rejected": rejected,
    }


def steps(trace: dict[str, Any] | None) -> list[Step]:
    """What the layer did, in order. Empty when it had nothing to add to the question."""
    if not trace:
        return []
    found: list[Step] = []
    for tool in trace["tools"]:
        if tool["tool"] == "search":
            documents = [_document(entry) for entry in trace["retrieved"]]
            found.append({"kind": "search", "text": tool["output"], "documents": documents})
        else:
            found.append({"kind": tool["tool"], "text": tool["output"]})
    used = trace["attempts"][trace["used_attempt"] - 1]
    found += [
        _draft(number, attempt)
        for number, attempt in enumerate(trace["attempts"], start=1)
        if attempt is not used
    ]
    if used["decisions"]:
        dropped = [d["sentence"] for d in used["decisions"] if not d["supported"]]
        kept = len(used["decisions"]) - len(dropped)
        found.append({"kind": "checked", "kept": kept, "dropped": dropped})
    if trace["removed_urls"]:
        found.append({"kind": "links_removed", "urls": trace["removed_urls"]})
    if not found:
        return []
    about = " and ".join(INTENT_NAMES[intent] for intent in trace["intents"]) or "nothing special"
    return [{"kind": "understood", "text": about}, *found]
