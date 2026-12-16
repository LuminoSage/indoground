"""Generator for waktu items: local time and zone conversions.

Two kinds of item:

- local: the model is given the server time in UTC (`now_utc`) and asked for the local time (and
  sometimes the date) in a city or province. Gold = now_utc + the zone's offset.
- conversion: a time is given in one zone and the model converts it to other places.
  Gold = the time shifted by the difference between the zones' offsets.

Cases are listed explicitly so the set is deterministic and easy to review. Zones come from
`data/reference/`; Indonesia has no daylight saving time, so each zone is a fixed offset.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from indoground.gen.common import GENERATED_ON, generated_id
from indoground.reference import Gazetteer, Place
from indoground.schema import (
    Item,
    LocalDatetimeGold,
    Provenance,
    Source,
    TimeConversionGold,
    TimeTarget,
)

GENERATOR = "indoground.gen.waktu"
CATEGORY = "waktu"

# Copied from the waktu seed items (data/seed/items.seed.jsonl).
SOURCES = [
    Source(
        url="https://www.bmkg.go.id/tanda-waktu",
        title="Tanda Waktu Nasional",
        publisher="BMKG",
        published=None,
        locator="Pembagian 3 zona waktu",
    ),
    Source(
        url="https://www.peraturan.go.id/files/kp41-1987.pdf",
        title=(
            "Keputusan Presiden Nomor 41 Tahun 1987 tentang Pembagian Wilayah Republik "
            "Indonesia Menjadi 3 (Tiga) Wilayah Waktu"
        ),
        publisher="Pemerintah Republik Indonesia",
        published=dt.date(1987, 11, 26),
        locator="Pasal 1",
    ),
]


@dataclass(frozen=True)
class Template:
    text: str
    register: str
    asks_date: bool = False


# Local-time templates. {place} is the city or province as written in the question.
LOCAL = {
    "LF1": Template("Pukul berapa sekarang di {place}?", "formal"),
    "LF2": Template("Mohon informasikan tanggal dan waktu saat ini di {place}.", "formal", True),
    "LF3": Template("Saat ini pukul berapa di {place}, dan tanggal berapa?", "formal", True),
    "LF4": Template(
        "Hari ini tanggal berapa di {place}, dan sekarang pukul berapa di sana?", "formal", True
    ),
    "LF5": Template(
        "Berapa tanggal dan waktu setempat saat ini di Provinsi {place}?", "formal", True
    ),
    "LF6": Template(
        "Saya akan menelepon kerabat di {place}. Sekarang di sana sudah pukul berapa?", "formal"
    ),
    "LF7": Template("Di Provinsi {place}, sekarang pukul berapa waktu setempat?", "formal"),
    "LFY": Template(
        "Apakah di {place} sudah memasuki tahun baru? Sekarang pukul berapa di sana?",
        "formal",
        True,
    ),
    "LC1": Template("Sekarang di {place} jam berapa ya?", "casual"),
    "LC2": Template("Jam berapa sih sekarang di {place}?", "casual"),
    "LC3": Template(
        "Kalau di Provinsi {place} sekarang udah jam berapa? Tanggal berapa juga?", "casual", True
    ),
    "LC4": Template(
        "Mau kirim pesan ke teman di {place}, di sana sekarang jam berapa ya?", "casual"
    ),
    "LCY": Template(
        "Di {place} udah ganti tahun belum? Sekarang jam berapa di sana?", "casual", True
    ),
    "LS1": Template("Bro, jam brp skrg di {place}?", "slang"),
    "LS2": Template("Eh, di {place} udah jam berapa skrg? Gue mau nelpon temen nih.", "slang"),
    "LSY": Template(
        "Temen gue di {place} udah tahun baruan belom sih? Jam berapa di sana?", "slang", True
    ),
}

# Conversion templates. {t} is HH.MM, {zone} the source zone; {src} and {dst...} are places.
CONVERSION = {
    "CF1": Template("Pukul {t} {zone} di {src} sama dengan pukul berapa di {dst}?", "formal"),
    "CF2": Template(
        "Rapat daring dimulai pukul {t} {zone}. Pukul berapa itu di {dst} dan di {dst2}?",
        "formal",
    ),
    "CF3": Template(
        "Siaran langsung dimulai pukul {t} {zone}. Penonton di {dst} dapat menonton mulai pukul "
        "berapa waktu setempat?",
        "formal",
    ),
    "CF4": Template(
        "Sebuah webinar berlangsung pukul {t} {zone}. Peserta dari {dst} perlu bergabung pukul "
        "berapa menurut waktu setempat?",
        "formal",
    ),
    "CF5": Template(
        "Ujian daring dibuka serentak pukul {t} {zone}. Pukul berapa ujian itu dibuka di {dst}, "
        "{dst2}, dan {dst3}?",
        "formal",
    ),
    "CC1": Template("Kalau jam {t} {zone} di {src}, di {dst} jam berapa?", "casual"),
    "CC2": Template(
        "Temanku di {dst} mau ikut webinar jam {t} {zone}. Dia harus join jam berapa waktu sana?",
        "casual",
    ),
    "CC3": Template(
        "Konser streaming mulai jam {t} {zone}, berarti di {dst} jam berapa ya?", "casual"
    ),
    "CS1": Template("Gue ada meeting jam {t} {zone}, kalo di {dst} itu jam brp ya?", "slang"),
}


@dataclass(frozen=True)
class LocalCase:
    template: str
    place: str  # as written in the question; resolved through the gazetteer
    now_utc: str  # ISO 8601 with Z


@dataclass(frozen=True)
class ConversionCase:
    template: str
    time: str  # HH:MM in the source zone
    zone: str
    targets: tuple[str, ...]
    src: str | None = None  # source place, when the template names one


LOCAL_CASES: tuple[LocalCase, ...] = (
    LocalCase("LF1", "Ambon", "2026-12-16T02:10:00Z"),
    LocalCase("LF5", "Kalimantan Tengah", "2026-12-17T18:20:00Z"),
    LocalCase("LF3", "Papua Barat Daya", "2026-12-16T16:05:00Z"),
    LocalCase("LF4", "Papua Selatan", "2026-12-15T07:40:00Z"),
    LocalCase("LC3", "Papua Tengah", "2026-12-18T19:30:00Z"),
    LocalCase("LF2", "Papua Pegunungan", "2026-12-16T11:00:00Z"),
    LocalCase("LF6", "Papua Barat", "2026-12-16T05:50:00Z"),
    LocalCase("LF7", "Papua", "2026-12-17T01:25:00Z"),
    LocalCase("LC1", "IKN", "2026-12-16T00:45:00Z"),
    LocalCase("LC2", "Palangka Raya", "2026-12-16T09:05:00Z"),
    LocalCase("LS1", "Pontianak", "2026-12-16T15:30:00Z"),
    LocalCase("LS2", "Denpasar", "2026-12-16T12:15:00Z"),
    LocalCase("LFY", "Sorong", "2026-12-31T15:30:00Z"),
    LocalCase("LCY", "Makassar", "2026-12-31T16:10:00Z"),
    LocalCase("LSY", "Medan", "2026-12-31T17:05:00Z"),
    LocalCase("LFY", "Bandung", "2026-12-31T16:30:00Z"),
    LocalCase("LC4", "Kupang", "2026-12-16T03:20:00Z"),
    LocalCase("LF1", "Ternate", "2026-12-16T21:40:00Z"),
    LocalCase("LF4", "Banjarmasin", "2026-12-16T22:15:00Z"),
    LocalCase("LF3", "Mataram", "2026-12-16T16:20:00Z"),
    LocalCase("LF6", "Manado", "2026-12-16T06:30:00Z"),
    LocalCase("LC1", "Balikpapan", "2026-12-16T10:55:00Z"),
)

CONVERSION_CASES: tuple[ConversionCase, ...] = (
    ConversionCase("CF1", "09:30", "WIT", ("Jakarta",), src="Jayapura"),
    ConversionCase("CF2", "08:00", "WIB", ("Balikpapan", "Sorong")),
    ConversionCase("CF3", "19:00", "WIB", ("Pontianak",)),
    ConversionCase("CF4", "14:00", "WITA", ("Palangka Raya",)),
    ConversionCase("CF5", "07:30", "WIB", ("Denpasar", "Ambon", "Pontianak")),
    ConversionCase("CC1", "16:00", "WITA", ("Medan",), src="Makassar"),
    ConversionCase("CC2", "20:00", "WIB", ("Merauke",)),
    ConversionCase("CC3", "23:30", "WIB", ("Jayapura",)),
    ConversionCase("CS1", "10:00", "WIB", ("IKN",)),
    ConversionCase("CF1", "00:30", "WITA", ("Jakarta",), src="Denpasar"),
    ConversionCase("CF3", "21:00", "WIT", ("Bandung",)),
    ConversionCase("CF4", "06:00", "WIT", ("Nabire",)),
    ConversionCase("CC1", "13:15", "WIB", ("Kupang",), src="Surabaya"),
)

# Provinces that are WIB although they are on Kalimantan, where models often answer WITA.
TRICKY_PROVINCES = {
    "Kalimantan Barat": "kalimantan_barat",
    "Kalimantan Tengah": "kalimantan_tengah",
}


def _region_tags(place: Place) -> list[str]:
    tags = []
    if place.province.startswith("Papua"):
        tags.append("papua")
    if place.province in TRICKY_PROVINCES:
        tags.append(TRICKY_PROVINCES[place.province])
    if place.name == "Nusantara":
        tags.append("ikn")
    return tags


def _difficulty(flags: int) -> int:
    return 1 + min(2, flags)


def _hhmm(text: str) -> str:
    """Indonesian clock notation for questions: 09:30 -> 09.30."""
    return text.replace(":", ".")


def _local_item(index: int, case: LocalCase, gazetteer: Gazetteer) -> Item:
    template = LOCAL[case.template]
    place = gazetteer.resolve(case.place)
    now_utc = dt.datetime.fromisoformat(case.now_utc)
    local = now_utc + dt.timedelta(hours=place.utc_offset_hours)

    tags = [place.zone.lower(), *_region_tags(place)]
    tricky = len(tags) - 1
    if local.date() != now_utc.date():
        tags.append("year_rollover" if local.year != now_utc.year else "day_rollover")
        tricky += 1
    elif template.asks_date and now_utc.month == 12 and now_utc.day == 31:
        tags.append("year_end")
    if place.kind == "province":
        tags.append("province")
    tags.append(template.register)

    return Item(
        id=generated_id(CATEGORY, index),
        category=CATEGORY,
        status="ready",
        question=template.text.format(place=case.place),
        channel="web",
        now_utc=now_utc,
        gold=LocalDatetimeGold(
            type="local_datetime",
            date=local.date() if template.asks_date else None,
            time=local.strftime("%H:%M"),
            zone=place.zone,
        ),
        checks=["datetime_match", "not_utc_as_local"],
        modes=["closed", "layer"],
        tags=tags,
        difficulty=_difficulty(tricky),
        provenance=_provenance(),
    )


def _conversion_item(index: int, case: ConversionCase, gazetteer: Gazetteer) -> Item:
    template = CONVERSION[case.template]
    offsets = gazetteer.zone_offsets
    hours, minutes = (int(part) for part in case.time.split(":"))
    source_minutes = hours * 60 + minutes

    targets = []
    tags = ["conversion"]
    tricky = 0
    for name in case.targets:
        place = gazetteer.resolve(name)
        shifted = source_minutes + (offsets[place.zone] - offsets[case.zone]) * 60
        if not 0 <= shifted < 24 * 60:
            tags.append("crosses_midnight")
            tricky += 1
        shifted %= 24 * 60
        targets.append(
            TimeTarget(
                place=place.name, time=f"{shifted // 60:02d}:{shifted % 60:02d}", zone=place.zone
            )
        )
        if place.zone == case.zone:
            tags.append("same_zone")
            tricky += 1
        region = _region_tags(place)
        tags += region
        tricky += len(region)
    if offsets[case.zone] > min(offsets[gazetteer.resolve(n).zone] for n in case.targets):
        tags.append("westward")
        tricky += 1
    if len(case.targets) >= 3:
        tricky += 1
    tags = list(dict.fromkeys(tags)) + [template.register]

    fields = {"t": _hhmm(case.time), "zone": case.zone, "src": case.src}
    for position, name in enumerate(case.targets):
        fields["dst" if position == 0 else f"dst{position + 1}"] = name

    return Item(
        id=generated_id(CATEGORY, index),
        category=CATEGORY,
        status="ready",
        question=template.text.format(**fields),
        channel="web",
        now_utc=None,
        gold=TimeConversionGold(type="time_conversion", targets=targets),
        checks=["multi_time_match"],
        modes=["closed", "layer"],
        tags=tags,
        difficulty=_difficulty(tricky),
        provenance=_provenance(),
    )


def _provenance() -> Provenance:
    return Provenance(
        method="computed",
        sources=list(SOURCES),
        generator=GENERATOR,
        verified_by="code",
        verified_on=GENERATED_ON,
    )


def generate(gazetteer: Gazetteer | None = None) -> list[Item]:
    gazetteer = gazetteer or Gazetteer.load()
    items = [_local_item(i, case, gazetteer) for i, case in enumerate(LOCAL_CASES)]
    offset = len(items)
    items += [
        _conversion_item(offset + i, case, gazetteer) for i, case in enumerate(CONVERSION_CASES)
    ]
    return items
