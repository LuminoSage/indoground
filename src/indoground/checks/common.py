"""Shared helpers for checks. A check is a pure function `(item, generation, extraction)`
returning a CheckResult; everything it needs that is not in the answer is in
`extraction.evidence` (SPEC 8)."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from indoground.schema import CheckResult, Extraction, Generation, Item

Check = Callable[[Item, Generation, Extraction], CheckResult]
LOCAL_ZONES = ("WIB", "WITA", "WIT")


def passed(name: str, **detail: Any) -> CheckResult:
    return CheckResult(name=name, status="pass", detail=detail)


def failed(name: str, tags: Iterable[str], **detail: Any) -> CheckResult:
    return CheckResult(
        name=name, status="fail", failure_tags=list(dict.fromkeys(tags)), detail=detail
    )


def not_applicable(name: str, reason: str) -> CheckResult:
    return CheckResult(name=name, status="na", detail={"reason": reason})


def unknown(name: str, reason: str) -> CheckResult:
    return CheckResult(name=name, status="unknown", detail={"reason": reason})


def unreadable(name: str, extraction: Extraction) -> CheckResult:
    """The answer could not be read for this check (regex found nothing, LLM off or failed)."""
    return unknown(name, extraction.error or "extraction found nothing usable")
