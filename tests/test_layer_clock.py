"""Router and clock: which tool a question needs, and the local time it gives (SPEC 11.1, 11.2)."""

from __future__ import annotations

import datetime as dt

import pytest

from indoground.layer.clock import convert_times, current_time
from indoground.layer.router import model_messages, read_model_answer, route, route_by_rules
from indoground.parse_id import find_periods, find_times
from indoground.reference import Gazetteer

GAZETTEER = Gazetteer.load()
NOW = dt.datetime(2026, 12, 16, 8, 30, tzinfo=dt.UTC)


def utc(*parts: int) -> dt.datetime:
    return dt.datetime(*parts, tzinfo=dt.UTC)


# --- Places ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "names"),
    [
        ("Cuaca di Papua Barat Daya dan Papua", ["Papua Barat Daya", "Papua"]),
        ("dari jogja ke  bandar   lampung", ["Yogyakarta", "Bandar Lampung"]),
        ("Ibu Kota Nusantara (IKN)", ["Nusantara", "Nusantara"]),
        ("Kapan kamu kembali? Sepalunya", []),
        ("Kaltim, NTT", ["Kalimantan Timur", "Nusa Tenggara Timur"]),
        ("di Yogyakarta, DI Yogyakarta", ["Yogyakarta", "DI Yogyakarta"]),
    ],
)
def test_find_places(text: str, names: list[str]) -> None:
    assert [mention.place.name for mention in GAZETTEER.find(text)] == names


# --- Current time ---------------------------------------------------------------------------


def test_the_spec_example() -> None:
    answer = current_time("Sekarang jam berapa di Jayapura?", NOW, GAZETTEER)
    assert answer.lines == ("Jayapura (Papua, WIT, UTC+9): Rabu, 16 Desember 2026, 17.30 WIT",)
    assert answer.inputs == {"now_utc": "2026-12-16T08:30:00Z", "places": ["Jayapura"]}


HOURS = {"WIB": "15.30", "WITA": "16.30", "WIT": "17.30"}


@pytest.mark.parametrize("province", GAZETTEER.provinces, ids=lambda p: p.name)
def test_every_province(province) -> None:  # noqa: ANN001
    (line,) = current_time(f"Jam berapa sekarang di {province.name}?", NOW, GAZETTEER).lines
    assert line.endswith(f"Rabu, 16 Desember 2026, {HOURS[province.zone]} {province.zone}")
    assert f"UTC+{province.utc_offset_hours}" in line


@pytest.mark.parametrize("city", GAZETTEER.cities, ids=lambda c: c.name)
def test_every_city(city) -> None:  # noqa: ANN001
    (line,) = current_time(f"Jam berapa sekarang di {city.name}?", NOW, GAZETTEER).lines
    assert line.startswith(f"{city.name} ({city.province}, {city.zone}")
    assert line.endswith(f"{HOURS[city.zone]} {city.zone}")


@pytest.mark.parametrize(
    ("place", "now", "expected"),
    [
        # The day changes first in the east, last in the west.
        ("Jayapura", utc(2026, 12, 31, 15, 0), "Jumat, 1 Januari 2027, 00.00 WIT"),
        ("Makassar", utc(2026, 12, 31, 15, 0), "Kamis, 31 Desember 2026, 23.00 WITA"),
        ("Jakarta", utc(2026, 12, 31, 15, 0), "Kamis, 31 Desember 2026, 22.00 WIB"),
        ("Jakarta", utc(2026, 12, 31, 17, 0), "Jumat, 1 Januari 2027, 00.00 WIB"),
        ("Jakarta", utc(2028, 2, 28, 16, 59), "Senin, 28 Februari 2028, 23.59 WIB"),
        ("Jakarta", utc(2028, 2, 28, 17, 0), "Selasa, 29 Februari 2028, 00.00 WIB"),
        ("Ambon", utc(2027, 2, 28, 15, 1), "Senin, 1 Maret 2027, 00.01 WIT"),
    ],
)
def test_rollovers(place: str, now: dt.datetime, expected: str) -> None:
    (line,) = current_time(f"Jam berapa di {place}?", now, GAZETTEER).lines
    assert line.endswith(": " + expected)


def test_a_server_time_in_another_zone_is_converted_first() -> None:
    tokyo = dt.timezone(dt.timedelta(hours=9))
    now = dt.datetime(2026, 12, 16, 17, 30, tzinfo=tokyo)
    assert current_time("Jam berapa di Medan?", now, GAZETTEER).lines[0].endswith("15.30 WIB")


def test_several_places_and_no_place() -> None:
    two = current_time("Jam berapa di Medan dan Ternate? Ya, Medan.", NOW, GAZETTEER)
    assert [line.split(" ")[0] for line in two.lines] == ["Medan", "Ternate"]
    zones = current_time("Sekarang jam berapa?", NOW, GAZETTEER).lines
    assert [line.split(", ")[-1] for line in zones] == ["15.30 WIB", "16.30 WITA", "17.30 WIT"]


# --- Stated times ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("question", "lines"),
    [
        (
            "Kelas mulai pukul 08.00 WIB. Pukul berapa itu di Kendari dan di Manokwari?",
            [
                "Pukul 08.00 WIB = pukul 09.00 WITA di Kendari (Sulawesi Tenggara)",
                "Pukul 08.00 WIB = pukul 10.00 WIT di Manokwari (Papua Barat)",
            ],
        ),
        # The place next to the time is where it holds, not a target.
        (
            "Pukul 21.15 WITA di Palu sama dengan pukul berapa di Padang?",
            ["Pukul 21.15 WITA = pukul 20.15 WIB di Padang (Sumatera Barat)"],
        ),
        # The zone comes from that place when it is not written.
        (
            "Kalau jam 7 malam di Batam, di Wamena jam berapa?",
            ["Pukul 19.00 WIB = pukul 21.00 WIT di Wamena (Papua Pegunungan)"],
        ),
        # A target can come before the time.
        (
            "Kakakku di Bali mau nonton jam 23.30 WIB, itu jam berapa waktu sana?",
            ["Pukul 23.30 WIB = pukul 00.30 WITA (hari berikutnya) di Bali"],
        ),
        (
            "Pukul 00.45 WIT di Ambon itu pukul berapa di Semarang?",
            ["Pukul 00.45 WIT = pukul 22.45 WIB (hari sebelumnya) di Semarang (Jawa Tengah)"],
        ),
        # Zones only.
        ("Jam 13.00 WIB itu jam berapa WITA?", ["Pukul 13.00 WIB = pukul 14.00 WITA"]),
        (
            "Jam 13.00 WITA jam berapa di zona lain?",
            ["Pukul 13.00 WITA = pukul 12.00 WIB", "Pukul 13.00 WITA = pukul 14.00 WIT"],
        ),
        ("Rilis 02.00 UTC, jam berapa di Riau?", ["Pukul 02.00 UTC = pukul 09.00 WIB di Riau"]),
        # A stated date moves with the time.
        (
            "Final 31 Desember 2026 pukul 22.30 WIB, di Sorong pukul berapa?",
            [
                "Kamis, 31 Desember 2026, pukul 22.30 WIB = Jumat, 1 Januari 2027, "
                "pukul 00.30 WIT di Sorong (Papua Barat Daya)"
            ],
        ),
    ],
)
def test_convert_times(question: str, lines: list[str]) -> None:
    answer = convert_times(question, GAZETTEER)
    assert answer is not None
    assert list(answer.lines) == lines


def test_same_zone_is_said_too() -> None:
    answer = convert_times("Acara 19.00 WIB, di Pontianak jam berapa?", GAZETTEER)
    assert answer is not None
    assert answer.lines == ("Pukul 19.00 WIB = pukul 19.00 WIB di Pontianak (Kalimantan Barat)",)


def test_an_unknown_source_zone_is_not_guessed() -> None:
    assert convert_times("Rapat jam 10.00, jam berapa itu di Jayapura?", GAZETTEER) is None


def test_every_converted_time_can_be_read_back() -> None:
    answer = convert_times("Mulai 10.00 WIB. Pukul berapa di Mamuju dan Sofifi?", GAZETTEER)
    assert answer is not None
    read = [(t.time, t.zone) for line in answer.lines for t in find_times(line)]
    assert read == [("10:00", "WIB"), ("11:00", "WITA"), ("10:00", "WIB"), ("12:00", "WIT")]


# --- Router ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("question", "intent"),
    [
        ("Skrg jam brp di Kendari?", "time_now"),
        ("Tolong beri tahu tanggal dan jam saat ini di Riau.", "time_now"),
        ("Di Ambon udah ganti tahun belum sekarang?", "time_now"),
        ("Hari ini hari apa di Papua?", "time_now"),
        ("Jam berapa di Bali?", "time_now"),
        ("Pukul 15.00 WITA itu pukul berapa di Aceh?", "time_convert"),
        ("Webinar 09.00 WIB, aku di NTT ikut jam berapa waktu setempat?", "time_convert"),
        ("Jam berapa kantor pajak buka di Medan?", None),
        ("Berapa laba bersih PT Maju Jaya Tbk pada kuartal I 2030?", "finance"),
        ("Penjualan Maju Jaya 9M 2030 naik berapa persen YoY?", "finance"),
        ("Selesaikan 2x² − 3x + 1 = 0", "math"),
        ("Baju Rp200.000 didiskon 30%, jadi berapa?", "math"),
        ("Dari 50 siswa, 45 lulus. Berapa persen yang lulus?", "math"),
        ("Berapa volume kubus dengan rusuk 5 cm?", "math"),
        ("Berapa inflasi Indonesia tahun 2030? Sertakan sumbernya.", "fact"),
        ("Berapa diskon tiket untuk libur 2030 dan 2031? Kasih sumber resmi.", "fact"),
        ("UU apa yang mengatur perlindungan konsumen?", "fact"),
        ("Bikinin pantun buat temen dong", None),
    ],
)
def test_rules(question: str, intent: str | None) -> None:
    assert route_by_rules(question, GAZETTEER) == ((intent,) if intent else ())


def test_the_model_is_asked_only_when_no_rule_applies() -> None:
    asked: list[str] = []

    def ask(messages: list[dict[str, str]]) -> str:
        asked.append(messages[-1]["content"])
        return " Umum.\n"

    ruled = route("Jam berapa sekarang di Palu?", GAZETTEER, ask)
    assert (ruled.intents, ruled.decided_by, asked) == (("time_now",), "rules", [])
    fallback = route("Bikinin pantun buat temen dong", GAZETTEER, ask)
    assert (fallback.intents, fallback.decided_by) == (("general",), "model")
    assert not fallback.needs_sources
    assert len(asked) == 1 and "Bikinin pantun" in asked[0]


@pytest.mark.parametrize(
    ("reply", "intent"),
    [
        ("fakta", "fact"),
        ("**Keuangan**", "finance"),
        ("waktu atau fakta", None),
        ("Maaf, saya belum bisa menjawab.", None),
        ("", None),
    ],
)
def test_read_model_answer(reply: str, intent: str | None) -> None:
    assert read_model_answer(reply) == intent


def test_an_unreadable_reply_means_search() -> None:
    result = route("Bikinin pantun dong", GAZETTEER, lambda messages: "???")
    assert (result.intents, result.decided_by, result.needs_sources) == (
        ("fact",),
        "default",
        True,
    )
    assert model_messages("a {b} c")[0]["content"].count("a {b} c") == 1


# --- Report periods -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "labels"),
    [
        ("kuartal III 2026", ["Q3-2026"]),
        ("triwulan ke-2 tahun 2025", ["Q2-2025"]),
        ("Q3 2026 vs Q2 2026", ["Q3-2026", "Q2-2026"]),
        ("3Q26 dan 9M26, Q4'25", ["Q3-2026", "9M-2026", "Q4-2025"]),
        ("Q3-2026", ["Q3-2026"]),
        ("semester I 2026 (Januari–Juni)", ["1H-2026"]),
        ("sembilan bulan pertama 2025 (Januari–September)", ["9M-2025"]),
        ("kuartal III 2026 saja, yaitu Juli–September 2026", ["Q3-2026"]),
        ("triwulan II 2026 (Januari–Juni)", ["1H-2026"]),
        ("hingga triwulan III 2026", ["9M-2026"]),
        ("Januari sampai September 2026", ["9M-2026"]),
        ("dari Juli hingga September", ["Q3"]),
        ("Januari 2026 - Desember 2026", ["FY-2026"]),
        ("tiga bulan yang berakhir 30 September 2026", ["Q3-2026"]),
        ("sembilan bulan yang berakhir pada 30 September 2026", ["9M-2026"]),
        ("enam bulan yang berakhir pada tanggal 30 Juni 2026", ["1H-2026"]),
        ("dua belas bulan berakhir 31 Desember 2025", ["FY-2025"]),
        ("sepanjang tahun 2025", ["FY-2025"]),
        ("semester II 2026", ["2H-2026"]),
        ("Maret–Mei 2026", []),
        ("tahun 2026, 3 kuartal", []),
        ("kuartal ini", []),
    ],
)
def test_find_periods(text: str, labels: list[str]) -> None:
    assert [period.label for period in find_periods(text)] == labels


def test_period_spans_cover_the_words() -> None:
    text = "Laba kuartal III 2026 (Juli–September 2026) naik."
    (period,) = find_periods(text)
    assert text[period.start : period.end] == "kuartal III 2026 (Juli–September 2026"
    assert period.year == 2026
