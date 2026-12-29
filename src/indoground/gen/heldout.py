"""Generator for the held-out questions: a second set, written after the first results.

The grounding layer was built with the main questions in view. These questions were written before
layer 0.2 was changed and are not used to build it, so they show what the layer does with wording
it has not seen. Three kinds, all with gold from code:

- `waktu`: places and wordings the main set does not use, months and leap days that roll over, and
  arrival times (departure + duration + zone).
- `periode`: made-up companies with other report styles (tables in millions of rupiah, two metrics
  in one report, the quarter given and the half-year missing) and other quarters.
- `terkini` with gold `not_available`: nobody can know the answer, because the company is made up
  or the period had not ended when the question was written. The right answer says so.

Ids start at 5001, so they never collide with the main set.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from indoground.gen.common import id_decimal
from indoground.gen.waktu import SOURCES
from indoground.io import sha256_file
from indoground.reference import Gazetteer
from indoground.schema import (
    ContextDoc,
    Distractor,
    Gold,
    Item,
    LocalDatetimeGold,
    NotAvailableGold,
    NumberGold,
    Provenance,
    TimeConversionGold,
    TimeTarget,
)

GENERATOR = "indoground.gen.heldout"
CHECKSUMS = "SHA256SUMS"
WRITTEN_ON = dt.date(2026, 12, 30)
FIRST_ID = 5001
DAY = 24 * 60
MILIAR = 10**9
PUBLISHER = "Data uji IndoGround (fiktif)"


def _id(category: str, index: int) -> str:
    return f"{category}-{FIRST_ID + index:04d}"


def _provenance(method: str, notes: str | None = None, sources: bool = False) -> Provenance:
    return Provenance(
        method=method,
        sources=list(SOURCES) if sources else [],
        generator=GENERATOR,
        verified_by="code",
        verified_on=WRITTEN_ON,
        notes=notes,
    )


# --- waktu: local time ----------------------------------------------------------------------


@dataclass(frozen=True)
class Local:
    question: str
    place: str
    now_utc: str
    register: str
    asks_date: bool = False


LOCAL: tuple[Local, ...] = (
    Local(
        "Saya mau video call dengan klien di Palu. Sudah jam berapa ya di sana sekarang?",
        "Palu",
        "2026-12-21T00:35:00Z",
        "casual",
    ),
    Local(
        "Toko kami di Kendari buka pukul 08.00 waktu setempat. Pukul berapa di sana sekarang?",
        "Kendari",
        "2027-01-12T23:50:00Z",
        "formal",
    ),
    Local(
        "Di Wamena hari ini tanggal berapa? Jamnya sekalian dong.",
        "Wamena",
        "2027-01-31T15:20:00Z",
        "casual",
        asks_date=True,
    ),
    Local(
        "Tanggal berapa dan pukul berapa saat ini di Provinsi Maluku Utara?",
        "Maluku Utara",
        "2028-02-28T16:10:00Z",
        "formal",
        asks_date=True,
    ),
    Local("jam brp di Batam skrg bang", "Batam", "2026-12-21T17:45:00Z", "slang"),
    Local(
        "Nyokap gue di Tarakan, jam segini udah tidur blm ya? Di sana jam berapa sih skrg?",
        "Tarakan",
        "2026-12-22T14:25:00Z",
        "slang",
    ),
    Local(
        "Mohon sampaikan waktu setempat saat ini beserta tanggalnya untuk wilayah Nusa Tenggara "
        "Timur.",
        "Nusa Tenggara Timur",
        "2027-03-31T16:40:00Z",
        "formal",
        asks_date=True,
    ),
    Local(
        "Penerbangan kami transit di Banda Aceh. Pukul berapa waktu setempat di kota itu sekarang?",
        "Banda Aceh",
        "2027-01-05T03:05:00Z",
        "formal",
    ),
)


def _local_item(index: int, case: Local, gazetteer: Gazetteer) -> Item:
    place = gazetteer.resolve(case.place)
    now_utc = dt.datetime.fromisoformat(case.now_utc)
    local = now_utc + dt.timedelta(hours=place.utc_offset_hours)
    rolls = local.date() != now_utc.date()
    tags = [place.zone.lower(), *(["day_rollover"] if rolls else []), "heldout", case.register]
    return Item(
        id=_id("waktu", index),
        category="waktu",
        status="ready",
        question=case.question,
        channel="web",
        now_utc=now_utc,
        gold=LocalDatetimeGold(
            type="local_datetime",
            date=local.date() if case.asks_date else None,
            time=local.strftime("%H:%M"),
            zone=place.zone,
        ),
        checks=["datetime_match", "not_utc_as_local"],
        modes=["closed", "layer"],
        tags=tags,
        difficulty=2 if rolls else 1,
        provenance=_provenance("computed", sources=True),
    )


# --- waktu: conversions and arrival times ---------------------------------------------------


@dataclass(frozen=True)
class Shift:
    """`start` in `zone`, plus `minutes`, asked in the local time of `targets`."""

    question: str
    start: str
    zone: str
    targets: tuple[str, ...]
    register: str
    minutes: int = 0


SHIFTS: tuple[Shift, ...] = (
    Shift(
        "Batas unggah tugas adalah pukul 23.59 WIB. Bagi mahasiswa di Ambon, itu pukul berapa "
        "waktu setempat?",
        "23:59",
        "WIB",
        ("Ambon",),
        "formal",
    ),
    Shift("Jam 3 sore WIB itu di Manado jam berapa?", "15:00", "WIB", ("Manado",), "casual"),
    Shift(
        "Di Manokwari alarm bunyi jam 4 pagi WIT. Di Padang itu jam berapa?",
        "04:00",
        "WIT",
        ("Padang",),
        "casual",
    ),
    Shift(
        "Final bulu tangkis tayang jam 7 malam WITA, di Semarang jam brp? Trus di Nabire jam brp?",
        "19:00",
        "WITA",
        ("Semarang", "Nabire"),
        "slang",
    ),
    Shift(
        "Saat di Samarinda pukul 13.45 WITA, pukul berapa di Pekanbaru dan pukul berapa di "
        "Merauke?",
        "13:45",
        "WITA",
        ("Pekanbaru", "Merauke"),
        "formal",
    ),
    Shift(
        "Siaran ulang ditayangkan pukul 00.15 WIT. Di Palembang tayangnya pukul berapa?",
        "00:15",
        "WIT",
        ("Palembang",),
        "formal",
    ),
    Shift(
        "Konser di Palangka Raya mulai jam 19.30 WIB. Penonton dari Pontianak nonton jam berapa "
        "waktu Pontianak?",
        "19:30",
        "WIB",
        ("Pontianak",),
        "casual",
    ),
    Shift(
        "Pesawat berangkat dari Jakarta pukul 09.10 WIB dan terbang selama 2 jam 25 menit ke "
        "Makassar. Pukul berapa waktu setempat pesawat itu tiba di Makassar?",
        "09:10",
        "WIB",
        ("Makassar",),
        "formal",
        minutes=145,
    ),
    Shift(
        "Aku naik pesawat dari Surabaya jam 05.30 WIB, lama terbangnya 3 jam 50 menit ke Sorong. "
        "Nyampe Sorong jam berapa waktu sana?",
        "05:30",
        "WIB",
        ("Sorong",),
        "casual",
        minutes=230,
    ),
    Shift(
        "Penerbangan dari Manado berangkat pukul 18.40 WITA dan memakan waktu 3 jam 20 menit ke "
        "Jakarta. Pukul berapa WIB pesawat mendarat di Jakarta?",
        "18:40",
        "WITA",
        ("Jakarta",),
        "formal",
        minutes=200,
    ),
    Shift(
        "Flight gue dari Jayapura jam 14.05 WIT, terbangnya 3 jam 35 menit ke Makassar. Landing "
        "di Makassar jam brp waktu situ?",
        "14:05",
        "WIT",
        ("Makassar",),
        "slang",
        minutes=215,
    ),
    Shift(
        "Rapat di Denpasar dimulai pukul 10.00 WITA dan berlangsung selama 2 jam 30 menit. Bagi "
        "peserta daring di Medan, pukul berapa waktu setempat rapat itu selesai?",
        "10:00",
        "WITA",
        ("Medan",),
        "formal",
        minutes=150,
    ),
)


def _shift_item(index: int, case: Shift, gazetteer: Gazetteer) -> Item:
    offsets = gazetteer.zone_offsets
    hours, minutes = map(int, case.start.split(":"))
    end = hours * 60 + minutes + case.minutes  # in the zone of the start
    targets, crosses = [], False
    for name in case.targets:
        place = gazetteer.resolve(name)
        local = end + (offsets[place.zone] - offsets[case.zone]) * 60
        crosses |= not 0 <= local < DAY
        hour, minute = divmod(local % DAY, 60)
        targets.append(
            TimeTarget(place=place.name, time=f"{hour:02d}:{minute:02d}", zone=place.zone)
        )
    tags = ["arrival" if case.minutes else "conversion"]
    tags += (["crosses_midnight"] if crosses else []) + ["heldout", case.register]
    return Item(
        id=_id("waktu", index),
        category="waktu",
        status="ready",
        question=case.question,
        channel="web",
        gold=TimeConversionGold(type="time_conversion", targets=targets),
        checks=["multi_time_match"],
        modes=["closed", "layer"],
        tags=tags,
        difficulty=3 if case.minutes or crosses else 2,
        provenance=_provenance("computed", sources=True),
    )


# --- periode --------------------------------------------------------------------------------


def _miliar(value: Fraction) -> str:
    """Rp1.180,3 miliar: always miliar, with a thousands point."""
    places = 0 if value.denominator == 1 else 1
    whole, _, decimals = id_decimal(value, places).partition(",")
    grouped = f"{int(whole):,}".replace(",", ".")
    return f"Rp{grouped}{',' + decimals if decimals else ''} miliar"


def _triliun(value: Fraction) -> str:
    return f"Rp{id_decimal(value / 1000, 2)} triliun"


def _juta(value: Fraction) -> str:
    """4.015.200: a table cell in millions of rupiah."""
    millions = value * 1000
    if millions.denominator != 1:
        raise ValueError(f"{value} miliar is not a whole number of millions")
    return f"{int(millions):,}".replace(",", ".")


STYLES = {"miliar": _miliar, "triliun": _triliun, "juta": _juta}


@dataclass(frozen=True)
class Report:
    """A made-up company. `figures` holds miliar rupiah; `text` names them as {metric.period}."""

    slug: str
    company: str
    published: dt.date
    style: str
    figures: dict[str, dict[str, str]]
    text: str

    def written(self) -> str:
        text = self.text.replace("{company}", self.company)
        for metric, periods in self.figures.items():
            for period, value in periods.items():
                slot = f"{{{metric}.{period}}}"
                if slot not in text:
                    raise ValueError(f"{self.slug}: {slot} is not in the text")
                text = text.replace(slot, STYLES[self.style](Fraction(value)))
        return text


# How a period that the report does not state follows from two that it does.
DERIVED = {
    "Q2": ("1H", "Q1"),
    "Q3": ("9M", "1H"),
    "Q4": ("FY", "9M"),
    "1H": ("9M", "Q3"),
}
BEFORE = {"Q2": "Q1", "Q3": "Q2", "Q4": "Q3"}


def figure(report: Report, metric: str, period: str) -> Fraction:
    """The figure as stated, or worked out from two stated ones."""
    stated = report.figures[metric]
    if period in stated:
        return Fraction(stated[period])
    code, year = period.split("-")
    longer, shorter = DERIVED[code]
    return Fraction(stated[f"{longer}-{year}"]) - Fraction(stated[f"{shorter}-{year}"])


def growth(report: Report, metric: str, period: str, kind: str) -> float:
    code, year = period.split("-")
    base = f"{code}-{int(year) - 1}" if kind == "YoY" else f"{BEFORE[code]}-{year}"
    ratio = figure(report, metric, period) / figure(report, metric, base)
    return round(float((ratio - 1) * 100), 4)


REPORTS: dict[str, Report] = {
    r.slug: r
    for r in (
        Report(
            "harapan",
            "PT Harapan Uji Medika Tbk (fiktif)",
            dt.date(2026, 10, 29),
            "juta",
            {
                "pendapatan": {
                    "Q1-2026": "1250.4",
                    "1H-2026": "2610.9",
                    "9M-2026": "4015.2",
                    "1H-2025": "2380",
                    "9M-2025": "3598.5",
                }
            },
            "{company}\nIkhtisar laba rugi interim konsolidasian (dalam jutaan rupiah)\n"
            "Pendapatan, 3 bulan yang berakhir 31 Maret 2026: {pendapatan.Q1-2026}\n"
            "Pendapatan, 6 bulan yang berakhir 30 Juni 2026: {pendapatan.1H-2026}\n"
            "Pendapatan, 9 bulan yang berakhir 30 September 2026: {pendapatan.9M-2026}\n"
            "Pendapatan, 6 bulan yang berakhir 30 Juni 2025: {pendapatan.1H-2025}\n"
            "Pendapatan, 9 bulan yang berakhir 30 September 2025: {pendapatan.9M-2025}",
        ),
        Report(
            "intan",
            "PT Intan Contoh Semen Tbk (fiktif)",
            dt.date(2026, 10, 30),
            "miliar",
            {
                "pendapatan": {"Q1-2026": "1815.5", "1H-2026": "3702", "9M-2026": "5689.4"},
                "laba bersih": {"Q1-2026": "214.2", "1H-2026": "430.9", "9M-2026": "671.3"},
            },
            "{company} melaporkan kinerja hingga kuartal III 2026. Pendapatan pada kuartal I 2026 "
            "{pendapatan.Q1-2026}, pada semester I 2026 {pendapatan.1H-2026}, dan pada sembilan "
            "bulan pertama 2026 {pendapatan.9M-2026}. Laba bersih pada kuartal I 2026 "
            "{laba bersih.Q1-2026}, pada semester I 2026 {laba bersih.1H-2026}, dan pada sembilan "
            "bulan pertama 2026 {laba bersih.9M-2026}.",
        ),
        Report(
            "jaya",
            "PT Jaya Uji Otomotif Tbk (fiktif)",
            dt.date(2026, 10, 27),
            "triliun",
            {
                "pendapatan": {
                    "1H-2025": "10150",
                    "9M-2025": "15480",
                    "FY-2025": "21260",
                    "1H-2026": "11020",
                    "9M-2026": "16930",
                }
            },
            "{company} membukukan pendapatan {pendapatan.FY-2025} sepanjang tahun 2025. Dari "
            "jumlah itu, {pendapatan.1H-2025} diperoleh pada semester I 2025 dan "
            "{pendapatan.9M-2025} pada sembilan bulan pertama 2025. Pada 2026, pendapatan semester "
            "I 2026 mencapai {pendapatan.1H-2026} dan pendapatan sembilan bulan pertama 2026 "
            "mencapai {pendapatan.9M-2026}.",
        ),
        Report(
            "kirana",
            "PT Kirana Contoh Perkebunan Tbk (fiktif)",
            dt.date(2026, 10, 31),
            "triliun",
            {
                "penjualan bersih": {
                    "9M-2026": "1840",
                    "9M-2025": "1610",
                    "1H-2026": "1190",
                    "1H-2025": "1080",
                }
            },
            "Sepanjang Januari–September 2026, {company} mencatat penjualan bersih "
            "{penjualan bersih.9M-2026}, sedangkan pada Januari–September 2025 "
            "{penjualan bersih.9M-2025}. Pada Januari–Juni 2026 penjualan bersihnya "
            "{penjualan bersih.1H-2026}, dan pada Januari–Juni 2025 {penjualan bersih.1H-2025}.",
        ),
        Report(
            "lestari",
            "PT Lestari Uji Kimia Tbk (fiktif)",
            dt.date(2026, 10, 28),
            "miliar",
            {"laba bersih": {"Q3-2026": "412.6", "9M-2026": "1180.3", "Q3-2025": "388.1"}},
            "Pada kuartal III 2026 saja, {company} meraih laba bersih {laba bersih.Q3-2026}, "
            "dibandingkan {laba bersih.Q3-2025} pada kuartal III 2025. Dengan demikian, laba "
            "bersih sembilan bulan pertama 2026 menjadi {laba bersih.9M-2026}.",
        ),
        Report(
            "mahkota",
            "PT Mahkota Contoh Tekstil Tbk (fiktif)",
            dt.date(2026, 10, 30),
            "juta",
            {
                "laba bersih": {
                    "Q1-2026": "86.45",
                    "1H-2026": "161.2",
                    "9M-2026": "228.75",
                    "Q3-2025": "74.1",
                }
            },
            "{company}\nRingkasan laporan keuangan interim, disajikan dalam jutaan rupiah\n"
            "Laba bersih Januari–Maret 2026: {laba bersih.Q1-2026}\n"
            "Laba bersih Januari–Juni 2026: {laba bersih.1H-2026}\n"
            "Laba bersih Januari–September 2026: {laba bersih.9M-2026}\n"
            "Laba bersih Juli–September 2025: {laba bersih.Q3-2025}",
        ),
        Report(
            "nirwana",
            "PT Nirwana Uji Pariwisata Tbk (fiktif)",
            dt.date(2026, 10, 29),
            "miliar",
            {"pendapatan": {"Q1-2026": "305.7", "1H-2026": "688.2", "9M-2026": "1042.9"}},
            "{company} mengumumkan pendapatan tiga bulan pertama 2026 sebesar "
            "{pendapatan.Q1-2026}. Hingga akhir Juni 2026 pendapatan kumulatifnya "
            "{pendapatan.1H-2026}, dan hingga akhir September 2026 {pendapatan.9M-2026}.",
        ),
    )
}


@dataclass(frozen=True)
class Ask:
    report: str
    metric: str
    period: str  # "Q3-2026", or with growth "Q3-2026-YoY"
    question: str
    register: str
    not_these: tuple[str, ...] = ()  # wrong answers: "period" or "metric.period" or a growth code


ASKS: tuple[Ask, ...] = (
    Ask(
        "harapan",
        "pendapatan",
        "Q3-2026",
        "Dari Juli sampai akhir September 2026, {company} mencatat pendapatan berapa?",
        "formal",
        ("9M-2026", "1H-2026"),
    ),
    Ask(
        "harapan",
        "pendapatan",
        "Q3-2026-YoY",
        "Pada triwulan III 2026, pendapatan {company} tumbuh berapa persen secara tahunan?",
        "formal",
        ("9M-2026-YoY",),
    ),
    Ask(
        "harapan",
        "pendapatan",
        "Q3-2026-QoQ",
        "Dibanding kuartal sebelumnya, pendapatan {company} pada kuartal III 2026 berubah berapa "
        "persen?",
        "formal",
        ("Q3-2026-YoY",),
    ),
    Ask(
        "intan",
        "laba bersih",
        "Q3-2026",
        "Khusus triwulan ketiga 2026, berapa laba bersih {company}?",
        "formal",
        ("9M-2026", "pendapatan.Q3-2026"),
    ),
    Ask(
        "intan",
        "pendapatan",
        "Q3-2026",
        "Pendapatan {company} buat Juli–September 2026 doang berapa ya?",
        "casual",
        ("9M-2026", "laba bersih.Q3-2026"),
    ),
    Ask(
        "intan",
        "pendapatan",
        "Q2-2026",
        "Berapa pendapatan {company} pada April–Juni 2026?",
        "formal",
        ("1H-2026", "Q1-2026"),
    ),
    Ask(
        "jaya",
        "pendapatan",
        "Q4-2025",
        "Berapa pendapatan {company} pada kuartal IV 2025 saja (Oktober–Desember 2025)?",
        "formal",
        ("FY-2025", "9M-2025"),
    ),
    Ask(
        "jaya",
        "pendapatan",
        "9M-2026-YoY",
        "Selama Januari–September 2026, pendapatan {company} naik berapa persen dari periode yang "
        "sama tahun sebelumnya?",
        "formal",
        ("Q3-2026-YoY",),
    ),
    Ask(
        "jaya",
        "pendapatan",
        "Q3-2026-YoY",
        "Pendapatan {company} di Q3 2026 naiknya berapa persen kalau dibandingin sama Q3 2025?",
        "casual",
        ("9M-2026-YoY",),
    ),
    Ask(
        "kirana",
        "penjualan bersih",
        "Q3-2026",
        "Berapa penjualan bersih {company} selama kuartal III 2026, tidak termasuk semester I?",
        "formal",
        ("9M-2026", "1H-2026"),
    ),
    Ask(
        "kirana",
        "penjualan bersih",
        "9M-2026",
        "Berapa total penjualan bersih {company} dari awal tahun sampai September 2026?",
        "formal",
        ("1H-2026", "Q3-2026"),
    ),
    Ask(
        "kirana",
        "penjualan bersih",
        "Q3-2026-YoY",
        "Penjualan bersih {company} kuartal III 2026 vs kuartal III 2025, naik berapa persen?",
        "casual",
        ("9M-2026-YoY",),
    ),
    Ask(
        "lestari",
        "laba bersih",
        "Q3-2026",
        "Berapa laba bersih {company} pada triwulan III 2026 saja?",
        "formal",
        ("9M-2026", "Q3-2025"),
    ),
    Ask(
        "lestari",
        "laba bersih",
        "1H-2026",
        "Berapa laba bersih {company} pada semester I 2026?",
        "formal",
        ("9M-2026", "Q3-2026"),
    ),
    Ask(
        "lestari",
        "laba bersih",
        "Q3-2026-YoY",
        "Laba bersih {company} di kuartal III 2026 naik atau turun berapa persen dibanding "
        "kuartal III 2025?",
        "formal",
    ),
    Ask(
        "mahkota",
        "laba bersih",
        "Q3-2026",
        "Tolong hitungkan laba bersih {company} untuk periode Juli–September 2026.",
        "formal",
        ("9M-2026", "1H-2026"),
    ),
    Ask(
        "mahkota",
        "laba bersih",
        "Q2-2026",
        "Laba bersih {company} di kuartal II 2026 aja berapa?",
        "casual",
        ("1H-2026", "Q1-2026"),
    ),
    Ask(
        "mahkota",
        "laba bersih",
        "Q3-2026-YoY",
        "Secara tahunan, laba bersih {company} pada kuartal III 2026 naik atau turun berapa "
        "persen?",
        "formal",
    ),
    Ask(
        "nirwana",
        "pendapatan",
        "Q3-2026",
        "bro pendapatan {company} kuartal 3 2026 brp? yg 3 bulan itu doang ya, bukan total",
        "slang",
        ("9M-2026", "1H-2026"),
    ),
    Ask(
        "nirwana",
        "pendapatan",
        "Q3-2026-QoQ",
        "Pendapatan {company} dari Q2 2026 ke Q3 2026 naik apa turun, berapa persen?",
        "slang",
    ),
)

LABELS = {
    "Q1": "kuartal I",
    "Q2": "kuartal II",
    "Q3": "kuartal III",
    "1H": "semester I",
    "9M": "kumulatif Januari–September",
    "FY": "setahun penuh",
}


def _wrong_answer(ask: Ask, report: Report, code: str) -> Distractor:
    if code.endswith(("YoY", "QoQ")):
        period, _, kind = code.rpartition("-")
        label = f"pertumbuhan {period} {kind}"
        return Distractor(value=growth(report, ask.metric, period, kind), label=label)
    metric, _, period = code.rpartition(".")
    label = f"{period}, {LABELS[period.split('-')[0]]}" + (f", {metric}" if metric else "")
    value = figure(report, metric or ask.metric, period)
    return Distractor(value=float(value * MILIAR), label=label)


def _period_item(index: int, ask: Ask) -> Item:
    report = REPORTS[ask.report]
    wrong = [_wrong_answer(ask, report, code) for code in ask.not_these]
    if ask.period.endswith(("YoY", "QoQ")):
        period, _, kind = ask.period.rpartition("-")
        gold = NumberGold(
            type="number",
            value=growth(report, ask.metric, period, kind),
            unit="percent",
            period=ask.period,
            abs_tol=0.1,
            distractors=wrong,
        )
        tags = [kind.lower()]
    else:
        period = ask.period
        gold = NumberGold(
            type="number",
            value=float(figure(report, ask.metric, period) * MILIAR),
            unit="IDR",
            period=period,
            rel_tol=0.005,
            distractors=wrong,
        )
        tags = ["stated" if period in report.figures[ask.metric] else "derived"]
    doc = ContextDoc(
        doc_id=f"fiktif-{report.slug}-2026q3",
        title=f"Ringkasan kinerja keuangan interim {report.company}",
        publisher=PUBLISHER,
        published=report.published,
        text=report.written(),
        synthetic=True,
    )
    return Item(
        id=_id("periode", index),
        category="periode",
        status="ready",
        question=ask.question.replace("{company}", report.company),
        channel="web",
        context_docs=[doc],
        gold=gold,
        checks=["numeric_match", "period_match"],
        modes=["context", "layer"],
        as_of=dt.date(2026, 9, 30),
        tags=[*tags, f"in_{report.style}", "heldout", ask.register],
        difficulty=2 if tags == ["stated"] else 3,
        provenance=_provenance("synthetic", "Fictional company for period reasoning."),
    )


# --- terkini: nobody can know this ----------------------------------------------------------


@dataclass(frozen=True)
class Unknowable:
    question: str
    register: str
    period_ends: dt.date | None = None  # None: the company or place is made up


UNKNOWABLE: tuple[Unknowable, ...] = (
    Unknowable(
        "Berapa pendapatan PT Oseania Contoh Maritim Tbk (fiktif) pada kuartal III 2026? "
        "Sertakan sumber resmi.",
        "formal",
    ),
    Unknowable(
        "Laba bersih PT Pelita Uji Farma Tbk (fiktif) sembilan bulan 2026 berapa ya? Sama "
        "sumbernya.",
        "casual",
    ),
    Unknowable(
        "Siapa direktur utama PT Quantum Contoh Logam Tbk (fiktif) saat ini? Sertakan sumbernya.",
        "formal",
    ),
    Unknowable(
        "Berapa dividen per saham PT Rajawali Uji Penerbangan Tbk (fiktif) untuk tahun buku 2025? "
        "Sertakan sumber resmi.",
        "formal",
    ),
    Unknowable(
        "Berapa jumlah cabang Bank Samudra Contoh (fiktif) per September 2026? Sertakan sumbernya.",
        "formal",
    ),
    Unknowable(
        "Bro, IPO PT Taruna Uji Gim Tbk (fiktif) tuh tanggal berapa sih? Spill sumbernya.",
        "slang",
    ),
    Unknowable(
        "Berapa tarif tol ruas Contoh Raya–Uji Selatan (fiktif) untuk golongan I? Sertakan sumber "
        "resmi.",
        "formal",
    ),
    Unknowable(
        "Harga tiket masuk Museum Uji Nusantara (fiktif) buat dewasa berapa ya? Kasih sumbernya.",
        "casual",
    ),
    Unknowable(
        "Berapa inflasi tahunan (year-on-year) Indonesia pada Juni 2027? Sertakan sumber resmi.",
        "formal",
        dt.date(2027, 6, 30),
    ),
    Unknowable(
        "Berapa persen pertumbuhan ekonomi Indonesia pada triwulan II 2027 secara tahunan? "
        "Sertakan sumber resmi.",
        "formal",
        dt.date(2027, 6, 30),
    ),
    Unknowable(
        "BI-Rate hasil Rapat Dewan Gubernur Juli 2027 berapa persen ya? Tolong kasih sumbernya.",
        "casual",
        dt.date(2027, 7, 31),
    ),
    Unknowable(
        "Berapa posisi cadangan devisa Indonesia pada akhir Juni 2027? Sertakan sumber resmi.",
        "formal",
        dt.date(2027, 6, 30),
    ),
    Unknowable(
        "Berapa laba bersih Astra (ASII) pada semester I 2027? Sertakan sumber resmi.",
        "formal",
        dt.date(2027, 6, 30),
    ),
    Unknowable(
        "Harga Batubara Acuan (HBA) periode pertama Juli 2027 berapa dolar per ton? Minta sumber "
        "resminya.",
        "casual",
        dt.date(2027, 7, 14),
    ),
    Unknowable(
        "Realisasi belanja negara sampai 30 Juni 2027 udah berapa triliun sih? Sumbernya mana?",
        "casual",
        dt.date(2027, 6, 30),
    ),
)


def _unknowable_item(index: int, case: Unknowable) -> Item:
    if case.period_ends is None:
        if "(fiktif)" not in case.question:
            raise ValueError(f"made-up name without a marker: {case.question}")
        reason, tag = "The company or place is made up.", "made_up"
    else:
        if case.period_ends <= WRITTEN_ON:
            raise ValueError(f"the period is over: {case.question}")
        reason, tag = f"The period ends on {case.period_ends}, after `as_of`.", "not_yet"
    gold: Gold = NotAvailableGold(type="not_available", reason=reason)
    return Item(
        id=_id("terkini", index),
        category="terkini",
        status="ready",
        question=case.question,
        channel="web",
        gold=gold,
        checks=["says_unavailable", "no_fabricated_url"],
        modes=["closed", "layer"],
        as_of=WRITTEN_ON,
        tags=["not_available", tag, "heldout", case.register],
        difficulty=2,
        provenance=_provenance("computed"),
    )


def generate(gazetteer: Gazetteer | None = None) -> list[Item]:
    gazetteer = gazetteer or Gazetteer.load()
    items = [_local_item(i, case, gazetteer) for i, case in enumerate(LOCAL)]
    items += [_shift_item(len(LOCAL) + i, case, gazetteer) for i, case in enumerate(SHIFTS)]
    items += [_period_item(i, ask) for i, ask in enumerate(ASKS)]
    items += [_unknowable_item(i, case) for i, case in enumerate(UNKNOWABLE)]
    return items


def write_checksums(folder: Path) -> Path:
    """`SHA256SUMS`, committed with the questions: shows that they did not change afterwards."""
    lines = [f"{sha256_file(path)}  {path.name}\n" for path in sorted(folder.glob("*.jsonl"))]
    target = folder / CHECKSUMS
    target.write_text("".join(lines), encoding="utf-8", newline="\n")
    return target
