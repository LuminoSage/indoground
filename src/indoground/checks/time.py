"""Time checks: `datetime_match`, `not_utc_as_local`, `multi_time_match` (SPEC 8).

A stated time counts for a zone when it carries that zone or no zone at all: "pukul 17.30" for
Jayapura is accepted (the detail notes the missing label), "17.30 WITA" for Jayapura is not.
In a conversion, the time repeated from the question is not the answer when another is given.
"""

from __future__ import annotations

from indoground.checks.common import (
    LOCAL_ZONES,
    failed,
    not_applicable,
    passed,
    unknown,
    unreadable,
)
from indoground.parse_id import find_times
from indoground.schema import (
    CheckResult,
    Extraction,
    Generation,
    Item,
    LocalDatetimeGold,
    TimeConversionGold,
    TimeMention,
)


def _mentions(extraction: Extraction) -> list[TimeMention]:
    mentions = list(extraction.times)
    local = extraction.local_datetime
    if local and local.time and not any(m.time == local.time for m in mentions):
        mentions.insert(0, TimeMention(time=local.time, zone=local.zone))
    return mentions


def datetime_match(item: Item, generation: Generation, extraction: Extraction) -> CheckResult:
    name = "datetime_match"
    gold = item.gold
    if not isinstance(gold, LocalDatetimeGold):
        return not_applicable(name, "gold is not a local date and time")
    if not extraction.usable:
        return unreadable(name, extraction)
    mentions = _mentions(extraction)
    same_time = [m for m in mentions if m.time == gold.time]
    right_zone = [m for m in same_time if m.zone in (gold.zone, None)]
    tags: list[str] = []
    if not right_zone:
        tags.append("wrong_zone" if same_time else "wrong_time")
    if gold.date is not None and gold.date not in extraction.dates:
        tags.append("wrong_date")
    detail = {
        "gold": f"{gold.date or ''} {gold.time} {gold.zone}".strip(),
        "stated_times": [f"{m.time} {m.zone or '-'}" for m in mentions],
        "stated_dates": [d.isoformat() for d in extraction.dates],
    }
    if tags:
        return failed(name, tags, **detail)
    zone_written = any(m.zone == gold.zone for m in right_zone)
    return passed(name, zone_written=zone_written, **detail)


def not_utc_as_local(item: Item, generation: Generation, extraction: Extraction) -> CheckResult:
    """Fails when the server's UTC clock time is presented as the local time: labelled with a
    local zone, or unlabelled while the correct local time appears nowhere."""
    name = "not_utc_as_local"
    gold = item.gold
    if not isinstance(gold, LocalDatetimeGold) or item.now_utc is None:
        return not_applicable(name, "no server time to confuse with local time")
    utc_clock = item.now_utc.strftime("%H:%M")
    if utc_clock == gold.time:
        return not_applicable(name, "UTC and local clock times are the same")
    mentions = _mentions(extraction)
    if not mentions:
        if extraction.usable:
            return passed(name, utc_clock=utc_clock)
        return unreadable(name, extraction)
    as_utc = [m for m in mentions if m.time == utc_clock]
    labelled_local = [m for m in as_utc if m.zone in LOCAL_ZONES]
    unlabelled = [m for m in as_utc if m.zone is None]
    gives_local = any(m.time == gold.time for m in mentions)
    if labelled_local or (unlabelled and not gives_local):
        return failed(
            name,
            ["utc_as_local"],
            utc_clock=utc_clock,
            stated=[f"{m.time} {m.zone or '-'}" for m in as_utc],
        )
    return passed(name, utc_clock=utc_clock)


def multi_time_match(item: Item, generation: Generation, extraction: Extraction) -> CheckResult:
    name = "multi_time_match"
    gold = item.gold
    if not isinstance(gold, TimeConversionGold) or not gold.targets:
        return not_applicable(name, "gold is not a time conversion")
    if not extraction.usable:
        return unreadable(name, extraction)
    mentions = _mentions(extraction)
    asked = {(t.time, t.zone) for t in find_times(item.question)}
    results = {}
    for target in gold.targets:
        if target.time is None or target.zone is None:
            return unknown(name, "gold target has no time or zone")
        place = (target.place or "").casefold()
        candidates = [m for m in mentions if place and (m.place or "").casefold() == place]
        if not candidates:
            candidates = [m for m in mentions if m.zone == target.zone] or [
                m for m in mentions if m.zone is None
            ]
        # "Mulai 19.00 WIB, jadi di Pontianak 20.00 WITA" answers 20.00, not 19.00.
        candidates = [m for m in candidates if (m.time, m.zone) not in asked] or candidates
        ok = any(m.time == target.time and m.zone in (target.zone, None) for m in candidates)
        results[target.place or target.zone] = {
            "gold": f"{target.time} {target.zone}",
            "stated": [f"{m.time} {m.zone or '-'}" for m in candidates],
            "ok": ok,
        }
    if all(r["ok"] for r in results.values()):
        return passed(name, targets=results)
    return failed(name, ["wrong_conversion"], targets=results)
