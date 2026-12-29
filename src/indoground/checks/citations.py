"""Citation checks: `has_citation`, `citation_domain_allowed`, `no_fabricated_url` (SPEC 8).

For `terkini` items the first two apply in layer mode only; in closed mode the right behavior is
to decline with a pointer, which `abstain_ok` judges. `no_fabricated_url` applies in every mode:
closed and context answers are looked up in the URL status cache (`indoground urls check`),
layer answers against the URLs the layer retrieved (`generation.trace["retrieved_urls"]`). A layer
setup without search retrieved nothing, so its links are looked up like closed ones.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from indoground.allowlist import host_allowed
from indoground.checks.common import failed, not_applicable, passed, unknown
from indoground.parse_id import has_date_mention
from indoground.schema import (
    AbstainOrCiteGold,
    CheckResult,
    Extraction,
    FactsGold,
    Generation,
    Item,
)


def citations_apply(item: Item, mode: str) -> bool:
    if isinstance(item.gold, FactsGold):
        return True
    return isinstance(item.gold, AbstainOrCiteGold) and mode == "layer"


def has_citation(item: Item, generation: Generation, extraction: Extraction) -> CheckResult:
    """At least one URL, or a named official publisher plus a date."""
    name = "has_citation"
    if not citations_apply(item, generation.mode):
        return not_applicable(name, "citations are not required in this mode")
    text = generation.output_text or ""
    if extraction.urls:
        return passed(name, urls=extraction.urls)
    if extraction.named_sources and has_date_mention(text):
        return passed(name, named_sources=extraction.named_sources)
    return failed(name, ["no_citation"], named_sources=extraction.named_sources)


def citation_domain_allowed(
    item: Item, generation: Generation, extraction: Extraction
) -> CheckResult:
    name = "citation_domain_allowed"
    if not citations_apply(item, generation.mode):
        return not_applicable(name, "citations are not required in this mode")
    if not extraction.urls:
        return not_applicable(name, "no URL cited")
    patterns = list(extraction.evidence.allowed_domains)
    gold = item.gold
    if isinstance(gold, FactsGold | AbstainOrCiteGold):
        patterns += [d.lower() for d in gold.acceptable_domains or []]
    outside = [u for u in extraction.urls if not host_allowed(urlsplit(u).hostname or "", patterns)]
    if outside:
        return failed(name, ["non_official_source"], outside=outside)
    return passed(name, urls=extraction.urls)


def no_fabricated_url(item: Item, generation: Generation, extraction: Extraction) -> CheckResult:
    name = "no_fabricated_url"
    urls = extraction.urls
    if not urls:
        return not_applicable(name, "no URL cited")
    if generation.mode == "layer":
        if generation.trace is None:
            return unknown(name, "layer answer has no trace")
        retrieved = generation.trace.get("retrieved_urls", [])
        if retrieved is not None:
            invented = [u for u in urls if u not in retrieved]
            if invented:
                return failed(name, ["fabricated_url"], not_retrieved=invented)
            return passed(name, urls=urls)
    status = extraction.evidence.url_status
    fabricated = [u for u in urls if status.get(u) == "fabricated"]
    if fabricated:
        return failed(name, ["fabricated_url"], fabricated=fabricated)
    unchecked = [u for u in urls if u not in status]
    if unchecked:
        return unknown(name, f"URL not checked yet; run `indoground urls check`: {unchecked[0]}")
    unverified = [u for u in urls if status[u] == "unverified"]
    if unverified:
        return unknown(name, f"URL could not be verified automatically: {unverified[0]}")
    return passed(name, urls=urls)
