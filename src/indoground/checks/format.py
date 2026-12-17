"""Format checks: `no_latex` and `no_markdown_artifacts` (SPEC 8). They read the raw output."""

from __future__ import annotations

import re

from indoground.checks.common import failed, not_applicable, passed, unknown
from indoground.schema import CheckResult, Extraction, Generation, Item

_LATEX = re.compile(
    r"\\[A-Za-z]+"  # backslash commands: \frac, \boxed, \times
    r"|\\[()\[\]]"  # \( \) \[ \] delimiters
    r"|\$\$[^$]+\$\$"  # display math
    r"|(?<![\w$])\$(?=\S)[^$\n]{1,200}(?<=\S)\$(?![\w$])"  # $...$ with something inside
    r"|\^\{|_\{"
)
_TABLE_ROW = re.compile(r"(?m)^\s*\|.*\|\s*$")
_TABLE_RULE = re.compile(r"(?m)^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$")
_HEADER = re.compile(r"(?m)^\s{0,3}#{1,6}\s+\S")
_BOLD = re.compile(r"\*\*[^*\n]+\*\*|__[^_\n]+__")


def no_latex(item: Item, generation: Generation, extraction: Extraction) -> CheckResult:
    name = "no_latex"
    text = generation.output_text
    if text is None:
        return unknown(name, "no output")
    tokens = [m[0] for m in _LATEX.finditer(text)]
    if tokens:
        return failed(name, ["raw_latex"], tokens=tokens[:5])
    return passed(name)


def no_markdown_artifacts(
    item: Item, generation: Generation, extraction: Extraction
) -> CheckResult:
    """Plain-text channel only: tables and `#` headers fail; `**bold**` only warns."""
    name = "no_markdown_artifacts"
    if item.channel != "plain_text":
        return not_applicable(name, "markdown renders on this channel")
    text = generation.output_text
    if text is None:
        return unknown(name, "no output")
    found = []
    if _TABLE_RULE.search(text) and _TABLE_ROW.search(text):
        found.append("table")
    if _HEADER.search(text):
        found.append("header")
    warnings = ["bold"] if _BOLD.search(text) else []
    if found:
        return failed(name, ["markdown_artifact"], found=found, warnings=warnings)
    return passed(name, warnings=warnings)
