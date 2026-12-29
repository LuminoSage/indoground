"""Registry of checks by name (SPEC 8).

`CHECKS` maps each name used in items to its function. `CHECK_NAMES` is what `data validate`
accepts; a test keeps the two in step.
"""

from __future__ import annotations

from indoground.checks.abstain import abstain_ok, says_unavailable
from indoground.checks.citations import citation_domain_allowed, has_citation, no_fabricated_url
from indoground.checks.common import Check
from indoground.checks.facts import facts_supported
from indoground.checks.format import no_latex, no_markdown_artifacts
from indoground.checks.math import math_values_match
from indoground.checks.numbers import numeric_match, period_match
from indoground.checks.time import datetime_match, multi_time_match, not_utc_as_local

CHECKS: dict[str, Check] = {
    "datetime_match": datetime_match,
    "not_utc_as_local": not_utc_as_local,
    "multi_time_match": multi_time_match,
    "numeric_match": numeric_match,
    "period_match": period_match,
    "math_values_match": math_values_match,
    "no_latex": no_latex,
    "no_markdown_artifacts": no_markdown_artifacts,
    "has_citation": has_citation,
    "citation_domain_allowed": citation_domain_allowed,
    "no_fabricated_url": no_fabricated_url,
    "facts_supported": facts_supported,
    "abstain_ok": abstain_ok,
    "says_unavailable": says_unavailable,
}

CHECK_NAMES: frozenset[str] = frozenset(CHECKS)
