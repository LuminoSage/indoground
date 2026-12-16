"""Registry of checks by name (SPEC 8).

Phase 1 only needs the names, so `data validate` can reject unknown checks. The check functions
are registered here in phase 3.
"""

from __future__ import annotations

CHECK_NAMES: frozenset[str] = frozenset(
    {
        "datetime_match",
        "not_utc_as_local",
        "multi_time_match",
        "numeric_match",
        "period_match",
        "math_values_match",
        "no_latex",
        "no_markdown_artifacts",
        "has_citation",
        "citation_domain_allowed",
        "no_fabricated_url",
        "facts_supported",
        "abstain_ok",
    }
)
