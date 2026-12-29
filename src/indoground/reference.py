"""Loaders for the province and city time-zone tables in `data/reference/`.

Indonesia has no daylight saving time, so a zone is a fixed UTC offset: WIB +7, WITA +8, WIT +9.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from indoground.paths import REFERENCE_DIR
from indoground.schema import ZONES


@dataclass(frozen=True)
class Province:
    name: str
    zone: str
    utc_offset_hours: int
    aliases: tuple[str, ...]


@dataclass(frozen=True)
class City:
    name: str
    province: str
    zone: str
    aliases: tuple[str, ...]


@dataclass(frozen=True)
class Place:
    """A resolved place name: a city or a province, with its zone."""

    name: str
    kind: str  # "city" or "province"
    province: str
    zone: str
    utc_offset_hours: int


@dataclass(frozen=True)
class PlaceMention:
    place: Place
    start: int
    end: int


class ReferenceDataError(ValueError):
    pass


def _aliases(raw: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in raw.split("|") if part.strip())


def load_provinces(path: Path | None = None) -> list[Province]:
    path = path or REFERENCE_DIR / "zones_by_province.csv"
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    provinces = [
        Province(
            name=row["province"].strip(),
            zone=row["zone"].strip(),
            utc_offset_hours=int(row["utc_offset_hours"]),
            aliases=_aliases(row.get("aliases") or ""),
        )
        for row in rows
    ]
    for province in provinces:
        if province.zone not in ZONES:
            raise ReferenceDataError(f"{province.name}: unknown zone {province.zone!r}")
    return provinces


def load_cities(path: Path | None = None) -> list[City]:
    path = path or REFERENCE_DIR / "cities.csv"
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    return [
        City(
            name=row["city"].strip(),
            province=row["province"].strip(),
            zone=row["zone"].strip(),
            aliases=_aliases(row.get("aliases") or ""),
        )
        for row in rows
    ]


class Gazetteer:
    """Resolve city names, province names and their aliases to a zone."""

    def __init__(self, provinces: list[Province], cities: list[City]) -> None:
        self.provinces = provinces
        self.cities = cities
        self._check_consistency()

    @classmethod
    def load(cls, reference_dir: Path | None = None) -> Gazetteer:
        reference_dir = reference_dir or REFERENCE_DIR
        return cls(
            load_provinces(reference_dir / "zones_by_province.csv"),
            load_cities(reference_dir / "cities.csv"),
        )

    @cached_property
    def zone_offsets(self) -> dict[str, int]:
        return {province.zone: province.utc_offset_hours for province in self.provinces}

    def _check_consistency(self) -> None:
        offsets: dict[str, int] = {}
        for province in self.provinces:
            known = offsets.setdefault(province.zone, province.utc_offset_hours)
            if known != province.utc_offset_hours:
                raise ReferenceDataError(
                    f"zone {province.zone} has two offsets: {known} and {province.utc_offset_hours}"
                )
        by_name = {province.name: province for province in self.provinces}
        for city in self.cities:
            province = by_name.get(city.province)
            if province is None:
                raise ReferenceDataError(f"{city.name}: unknown province {city.province!r}")
            if province.zone != city.zone:
                raise ReferenceDataError(
                    f"{city.name}: zone {city.zone} differs from {city.province} ({province.zone})"
                )

    @cached_property
    def _index(self) -> dict[str, Place]:
        index: dict[str, Place] = {}
        by_name = {province.name: province for province in self.provinces}
        for province in self.provinces:
            place = Place(
                province.name, "province", province.name, province.zone, province.utc_offset_hours
            )
            for key in (province.name, *province.aliases):
                index.setdefault(key.casefold(), place)
        # Cities win over provinces on a shared name (Gorontalo); both resolve to the same zone.
        for city in self.cities:
            offset = by_name[city.province].utc_offset_hours
            place = Place(city.name, "city", city.province, city.zone, offset)
            for key in (city.name, *city.aliases):
                index[key.casefold()] = place
        return index

    def resolve(self, name: str) -> Place:
        place = self._index.get(name.strip().casefold())
        if place is None:
            raise ReferenceDataError(f"unknown place: {name!r}")
        return place

    @cached_property
    def _mention(self) -> re.Pattern[str]:
        # Longest name first, so "Papua Barat Daya" is not read as "Papua Barat" or "Papua".
        names = sorted(self._index, key=len, reverse=True)
        options = "|".join(re.escape(name).replace(r"\ ", r"\s+") for name in names)
        return re.compile(rf"(?<!\w)(?:{options})(?!\w)", re.I)

    def find(self, text: str) -> list[PlaceMention]:
        """Every place named in the text, in order."""
        found = []
        for match in self._mention.finditer(text):
            name, start = re.sub(r"\s+", " ", match[0]), match.start()
            if name.startswith("di "):  # "di Yogyakarta": the word "in", not "DI Yogyakarta"
                name = name.removeprefix("di ")
                start = match.end() - len(name)
            found.append(PlaceMention(self.resolve(name), start, match.end()))
        return found
