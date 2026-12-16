"""Reference time-zone tables: coverage, consistency and the known trouble spots."""

from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

import pytest

from indoground.reference import City, Gazetteer, ReferenceDataError, load_provinces

PAPUA_PROVINCES = [
    "Papua",
    "Papua Barat",
    "Papua Barat Daya",
    "Papua Selatan",
    "Papua Tengah",
    "Papua Pegunungan",
]
IANA = {"WIB": "Asia/Jakarta", "WITA": "Asia/Makassar", "WIT": "Asia/Jayapura"}


@pytest.fixture(scope="module")
def gazetteer() -> Gazetteer:
    return Gazetteer.load()


def test_thirty_eight_provinces() -> None:
    provinces = load_provinces()
    assert len(provinces) == 38
    assert len({p.name for p in provinces}) == 38


def test_zone_offsets_match_iana(gazetteer: Gazetteer) -> None:
    moment = dt.datetime(2026, 12, 16, tzinfo=dt.UTC)
    for zone, offset in gazetteer.zone_offsets.items():
        iana_offset = moment.astimezone(ZoneInfo(IANA[zone])).utcoffset()
        assert iana_offset == dt.timedelta(hours=offset), zone


@pytest.mark.parametrize(
    ("place", "zone"),
    [
        ("Kalimantan Barat", "WIB"),
        ("Kalimantan Tengah", "WIB"),
        ("Pontianak", "WIB"),
        ("Palangka Raya", "WIB"),
        ("Kalimantan Selatan", "WITA"),
        ("Kalimantan Timur", "WITA"),
        ("Kalimantan Utara", "WITA"),
        ("IKN", "WITA"),
        ("Ibu Kota Nusantara", "WITA"),
        ("Bali", "WITA"),
        ("Maluku Utara", "WIT"),
        *[(name, "WIT") for name in PAPUA_PROVINCES],
    ],
)
def test_known_zones(gazetteer: Gazetteer, place: str, zone: str) -> None:
    assert gazetteer.resolve(place).zone == zone


def test_aliases_and_case(gazetteer: Gazetteer) -> None:
    assert gazetteer.resolve("jogja").name == "Yogyakarta"
    assert gazetteer.resolve("Kaltim").name == "Kalimantan Timur"
    assert gazetteer.resolve("IKN").name == "Nusantara"


def test_unknown_place(gazetteer: Gazetteer) -> None:
    with pytest.raises(ReferenceDataError):
        gazetteer.resolve("Atlantis")


def test_city_zone_must_match_province() -> None:
    provinces = load_provinces()
    bad_city = City(name="Pontianak", province="Kalimantan Barat", zone="WITA", aliases=())
    with pytest.raises(ReferenceDataError, match="differs"):
        Gazetteer(provinces, [bad_city])
