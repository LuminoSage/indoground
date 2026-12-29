"""Clock tool: Indonesian local time, computed instead of guessed (SPEC 11 step 2).

Indonesia has no daylight saving time, so a zone is a fixed offset from UTC (`reference.py`).
Two jobs: the current time in the places a question names, and a stated time in other places.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass

from indoground.format_id import clock_text, long_date
from indoground.parse_id import ParsedTime, find_dates, find_times, normalize_text
from indoground.reference import Gazetteer, Place

LOCAL_ZONES = ("WIB", "WITA", "WIT")
_ZONE_WORD = re.compile(r"\b(?:WIB|WITA|WIT)\b")
# "09.00 WIB di Jakarta": the place right after a time says where that time holds.
_AT = re.compile(r"(?i)^\s*(?:waktu\s+)?(?:di\s+)?(?:kota\s+|provinsi\s+)?$")
_DAY_SHIFT = {1: " (hari berikutnya)", -1: " (hari sebelumnya)"}


@dataclass(frozen=True)
class ClockAnswer:
    """One tool result: the lines the model reads, and what they were computed from."""

    inputs: dict[str, object]
    lines: tuple[str, ...]


def _unique(places: list[Place]) -> list[Place]:
    return list(dict.fromkeys(places))


def _about(place: Place) -> str:
    inside = "" if place.kind == "province" else f"{place.province}, "
    return f"{place.name} ({inside}{place.zone}, UTC+{place.utc_offset_hours})"


def _local(now_utc: dt.datetime, hours: int) -> dt.datetime:
    return now_utc.astimezone(dt.UTC) + dt.timedelta(hours=hours)


def current_time(question: str, now_utc: dt.datetime, gazetteer: Gazetteer) -> ClockAnswer:
    """`Jayapura (Papua, WIT, UTC+9): Rabu, 16 Desember 2026, 17.30 WIT`, one line per place.
    Without a known place, one line for each of the three zones."""
    places = _unique([mention.place for mention in gazetteer.find(normalize_text(question))])
    where = [(_about(p), p.zone, p.utc_offset_hours) for p in places] or [
        (f"{zone} (UTC+{hours})", zone, hours) for zone, hours in gazetteer.zone_offsets.items()
    ]
    lines = []
    for about, zone, hours in where:
        local = _local(now_utc, hours)
        lines.append(f"{about}: {long_date(local.date())}, {clock_text(local)} {zone}")
    inputs = {
        "now_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "places": [p.name for p in places] or list(gazetteer.zone_offsets),
    }
    return ClockAnswer(inputs, tuple(lines))


def convert_times(question: str, gazetteer: Gazetteer) -> ClockAnswer | None:
    """A stated time in the other places (or zones) the question names. None when the question
    does not say in which zone its time holds: that is for the user to answer, not to guess."""
    text = normalize_text(question)
    offsets = {**gazetteer.zone_offsets, "UTC": 0}
    mentions = gazetteer.find(text)
    dates = find_dates(text)
    day = dates[0].date if len(dates) == 1 else None
    lines: list[str] = []
    sources: set[Place] = set()
    stated: list[tuple[ParsedTime, str]] = []
    for time in find_times(text):
        after = [m for m in mentions if m.start >= time.end]
        here = after[0].place if after and _AT.match(text[time.end : after[0].start]) else None
        zone = time.zone or (here.zone if here else None)
        if zone not in offsets:
            continue
        if here and here.zone == zone:
            sources.add(here)
        stated.append((time, zone))
    targets = [
        (f"di {p.name} ({p.province})" if p.kind == "city" else f"di {p.name}", p.zone)
        for p in _unique([m.place for m in mentions])
        if p not in sources
    ]
    if not targets:
        named = [z for z in dict.fromkeys(_ZONE_WORD.findall(text))]
        used = {zone for _, zone in stated}
        rest = [z for z in named if z not in used] or [z for z in LOCAL_ZONES if z not in used]
        targets = [("", zone) for zone in rest]
    for time, zone in stated:
        base = dt.datetime.combine(day or dt.date(2000, 1, 3), dt.time.fromisoformat(time.time))
        for where, target in targets:
            local = base + dt.timedelta(hours=offsets[target] - offsets[zone])
            shift = "" if day else _DAY_SHIFT.get((local.date() - base.date()).days, "")
            left = f"{long_date(base.date())}, " if day else ""
            right = f"{long_date(local.date())}, " if day else ""
            result = f"{left}pukul {clock_text(time.time)} {zone} = "
            result += f"{right}pukul {clock_text(local)} {target}{shift}"
            lines.append((result + f" {where}").strip())
    if not lines:
        return None
    lines = [line[0].upper() + line[1:] for line in dict.fromkeys(lines)]
    inputs = {
        "times": [f"{time.time} {zone}" for time, zone in stated],
        "to": [where.removeprefix("di ") or zone for where, zone in targets],
    }
    return ClockAnswer(inputs, tuple(lines))
