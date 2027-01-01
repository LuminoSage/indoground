"""Read a company's figures from more styles of report (layer 0.3, SPEC 11 step 4).

Layer 0.2 reads sentences that name the measure, the period and "Rp... miliar" in that order. Many
reports do not: a table gives its unit once in the heading, a column has its period on top, a
sentence puts the amount before the period.

It is as strict as before about what it takes. Every amount gets one of three verdicts: it is the
company's own total for a period, it is something else (a segment, a target, the assets), or it is
not clear. The unclear ones are counted, because "the report does not give this figure" may only be
said when nothing in the report was left unread.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from indoground.layer.passages import Passage
from indoground.layer.period import Figure, PeriodKey, company_words
from indoground.layer.report_periods import dated_periods, find_report_periods, repeats
from indoground.layer.sentences import split_sentences
from indoground.parse_id import (
    ParsedNumber,
    ParsedPeriod,
    find_numbers,
    normalize_text,
    parse_decimal,
)

MEASURES: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (name, re.compile(rf"(?i)\b(?:{words})(?:nya)?\b"))
    for name, words in (
        (
            "pendapatan",
            r"(?:pendapatan|penjualan|omzet|omset)"
            r"(?:\s+(?:bersih|neto|usaha|konsolidasi(?:an)?))*",
        ),
        ("laba bersih", r"(?:laba|keuntungan)\s+(?:bersih|neto)(?:\s+konsolidasi(?:an)?)?"),
        ("laba usaha", r"laba\s+(?:usaha|operasi(?:onal)?)"),
        ("laba kotor", r"laba\s+(?:kotor|bruto)"),
        ("laba sebelum pajak", r"laba\s+sebelum\s+pajak(?:\s+penghasilan)?"),
        ("EBITDA", r"ebitda"),
    )
)
# Words that may name the measure in another way. With one of them in the report, "not mentioned"
# would be too bold.
_MENTIONS = {
    "pendapatan": re.compile(r"(?i)pendapatan|penjualan|om[sz]et|revenue|sales"),
    "EBITDA": re.compile(r"(?i)ebitda"),
}
_ANY_PROFIT = re.compile(r"(?i)\blaba|\brugi|untung|profit|income")
# Words that may stand between a measure and its amount without changing what is measured.
_NEUTRAL = frozenset(
    "bersih neto konsolidasi konsolidasian perseroan perusahaan grup group entitas anak dan yang"
    " sebesar senilai mencapai tercatat tercatatnya menjadi adalah sekitar ini pada untuk di"
    " selama sepanjang periode dalam mencatat mencatatkan membukukan melaporkan meraih meraup"
    " tumbuh naik meningkat turun menurun yoy qoq secara tahunan kuartalan persen pt tbk persero"
    " fiktif hingga sampai per dari dibandingkan dibanding tahun lalu sebelumnya sama"
    " sementara sedangkan adapun yaitu yakni itu tersebut"
    " akhir saja hanya total jumlah jumlahnya angka angkanya nilainya kumulatif kumulatifnya"
    " diperoleh dibukukan diraih dicapai dihasilkan berhasil sebanyak masing berturut turut atau"
    " setara sehingga demikian dengan kemudian lalu sedang serta juga kembali lebih tinggi rendah"
    " interim khusus sendiri rupiah ribu ribuan juta jutaan miliar miliaran triliun nya".split()
)
# The amount is part of the measure, or a plan.
_PART = re.compile(
    r"(?i)\b(?:segmen|divisi|lini|bisnis|unit\s+usaha|bunga|nonbunga|ekspor|domestik|luar\s+negeri"
    r"|lain-lain|lainnya|terdiri|produk|wilayah|cabang|per\s+saham|per\s+bulan|rata-rata|target|menargetkan|ditargetkan"
    r"|proyeksi|diproyeksikan|panduan|diperkirakan|perkiraan|estimasi|konsensus"
    r"|(?:entitas\s+)?induk\s+saja|(?<!dan )anak\s+(?:usaha|perusahaan))(?:nya)?\b"
)
# The amount is a difference: "naik Rp0,5 triliun", "Rp0,5 triliun lebih tinggi".
_DIFFERENCE = re.compile(
    r"(?i)\b(?:naik|turun|meningkat|menurun|tumbuh|bertambah|berkurang|selisih(?:nya)?|kenaikan(?:nya)?"
    r"|penurunan(?:nya)?|peningkatan(?:nya)?|lebih\s+\w+)\s*(?:(?:sebesar|senilai|sebanyak|sekitar)\s*)?$"
)
_MORE_THAN = re.compile(
    r"(?i)^\s*(?:lebih\s+(?:tinggi|rendah|besar|kecil|banyak)|di\s+(?:atas|bawah))\b"
)
_LISTED = re.compile(r"\bPT\s+((?:[A-Z]\w*\s*)+)")
_FOREIGN = re.compile(r"(?i)\b(?:usd|dolar|dollar)\b|US\$")
# The amount is something else altogether.
_OTHER = re.compile(
    r"(?i)\b(?:aset|liabilitas|utang|hutang|ekuitas|modal|kas|dividen|beban|biaya|kredit|pinjaman"
    r"|simpanan|dana|investasi|pajak|harga|kapitalisasi|obligasi|cadangan|tabungan|deposito|giro"
    r"|transaksi|gtv)(?:nya)?\b"
)
_LOSS = re.compile(r"(?i)\b(?:rugi|kerugian)\b")
_HEADING_UNIT = re.compile(
    r"(?i)\bdalam\s+(?:satuan\s+)?(?P<a>ribuan|jutaan|miliaran|triliunan|ribu|juta|miliar|triliun)"
    r"(?:\s+(?:rupiah|rp|idr))?\b(?!\s+(?:ton|unit|saham|lembar|orang|pelanggan|dolar|dollar|usd))"
    r"|(?<![\d.,])\b(?:rp|idr)\.?\s*(?P<b>ribu|juta|miliar|triliun)\b"
    r"|\bin\s+(?P<c>thousands|millions|billions)\s+of\s+(?:indonesian\s+)?rupiah\b"
)
_UNITS = {
    **{"ribu": 3, "ribuan": 3, "thousands": 3, "juta": 6, "jutaan": 6, "millions": 6},
    **{"miliar": 9, "miliaran": 9, "billions": 9, "triliun": 12, "triliunan": 12},
}
_SCALES = ((12, "triliun"), (9, "miliar"), (0, "juta"))
_WRAPPED = re.compile(
    r"(?i)(?:,|\b(?:mencapai|sebesar|senilai|menjadi|dari|pada|untuk|di|dan|atau|dengan|kuartal"
    r"|triwulan|semester|tahun|hingga|sampai|dibanding(?:kan)?|rp|i{1,3}|iv|maret|juni|september"
    r"|desember))$"
)
_BARE = re.compile(r"\d[\d.,]*")
_NOTE = re.compile(r"\d{1,2}")
_DIRECTLY = re.compile(
    r"(?i)^\s*\(?\s*(?:(?:diperoleh|dicatat|tercatat|dibukukan|diraih|dicapai|dihasilkan)\s+)?"
    r"(?:pada|untuk|di|selama|sepanjang|dalam|per)?\s*(?:periode\s+)?$"
)
_ONLY_BLANK = re.compile(r"^\s*[:=]?\s*$")
_COMPARED = re.compile(r"(?i)\b(?:dari|dibanding(?:kan)?|versus|vs\.?)\s*$")
_BECOMES = re.compile(r"(?i)\bmenjadi\s*$")
_AND = re.compile(r"(?i)\s*(?:,|dan|serta|maupun|,\s*dan)\s*")
_CLAUSE = re.compile(r"(?i)[,;:]\s|\b(?:sedangkan|sementara|serta|dan|namun|tetapi)\b")
_REMARK = re.compile(
    r"(?i)[,;.]\s|\s(?:dengan|yang|di\s+mana|seiring|karena|berkat|ditopang|didorong|terutama"
    r"|sejalan)\s"
)
# A share of a total, or a whole quarter that "contributes": not clear either way.
_SHARE = re.compile(r"(?i)\b(?:berasal|bersumber|\w*(?:s|ny)umbang\w*|\w*kontribu\w*)\b")
_COST = re.compile(
    r"(?i)\b(?:beban|biaya|harga|margin|rasio)(?:\s+pokok)?(?:\s+(?:usaha|operasional))?\s*$"
)
_IN_TURN = re.compile(r"(?i)\bmasing-masing\b|\bberturut-turut\b")
_THREE_MONTHS = re.compile(r"(?i)\b(?:tiga|3)\s+bulan\b|\b(?:april|juli|oktober)\b")
_ALONE_AFTER = re.compile(r"(?i)^\s+(?:saja|aja|doang|sendiri|itu\s+sendiri)\b")
_ALONE_BEFORE = re.compile(r"(?i)\b(?:khusus|hanya)\s+(?:(?:pada|untuk|di)\s+)?$")
_TABLE_FIGURE = 1000  # smaller numbers without a unit are notes, pages and counts
MAX_RUPIAH = Decimal(10) ** 16  # ten thousand trillion: a table unit was applied twice


@dataclass(frozen=True)
class Stated(Figure):
    """A figure as the report writes it. `three_months` is set when it surely covers one quarter."""

    step: Decimal = Decimal(1)  # the smallest difference its rounding can show


@dataclass
class Reading:
    figures: list[Stated] = field(default_factory=list)
    unclear: list[str | None] = field(default_factory=list)  # measure of each; None: not known

    def complete_for(self, metric: str) -> bool:
        return not any(name in (None, metric) for name in self.unclear)


@dataclass(frozen=True)
class Amount:
    number: ParsedNumber
    value: Decimal
    scale: str
    step: Decimal


def measure_of(text: str) -> str | None:
    found = [(m.start(), -m.end(), name) for name, p in MEASURES for m in p.finditer(text)]
    return min(found)[2] if found else None


def mentions(text: str, metric: str) -> bool:
    return bool(_MENTIONS.get(metric, _ANY_PROFIT).search(text))


def heading_unit(text: str) -> int | None:
    """The power of ten of "dalam jutaan rupiah" or "(Rp miliar)"."""
    match = _HEADING_UNIT.search(text)
    return _UNITS[(match["a"] or match["b"] or match["c"]).lower()] if match else None


def _decimals(text: str) -> int:
    """Digits after the decimal comma: 1 in "430,9", 0 in "1.250.400"."""
    tail = re.search(r"[.,](\d+)$", text)
    return 0 if tail is None or len(tail[1]) == 3 else len(tail[1])


def _read_amount(number: ParsedNumber, text: str, unit: int | None) -> Amount | None:
    """None for a number that is not an amount of money."""
    digits = _BARE.search(number.text)
    written = parse_decimal(digits[0].rstrip(".,")) if digits else None
    if digits is None or not written or number.unit not in ("IDR", None) or number.value <= 0:
        return None
    if text[number.start - 1 : number.start] == "(" and text[number.end : number.end + 1] == ")":
        return None  # brackets mean a loss in a table
    value = Decimal(repr(number.value))
    decimals = _decimals(digits[0].rstrip(".,"))
    power = (value / written).quantize(Decimal(1), ROUND_HALF_UP).adjusted()  # of "miliar": 9
    if power:
        if number.unit is None:
            return None  # "1,2 miliar saham"
        scale = next(name for least, name in _SCALES if power >= least)
    else:
        if number.unit is None and unit is None:
            return None
        power = unit or 0
        if number.unit and unit and written >= 10**8:
            return None  # "Rp500.000.000" next to a table in millions: either could be meant
        if value * Decimal(10) ** power > MAX_RUPIAH:
            power = 0
        value *= Decimal(10) ** power
        scale = next(name for least, name in _SCALES[1:] if value >= 10**least)
    step = Decimal(10) ** (power - decimals)
    return Amount(number, value.quantize(Decimal(1), ROUND_HALF_UP), scale, step)


def _unwrapped(text: str) -> list[str]:
    """Lines, with a sentence that runs on over the next line put together again."""
    lines: list[str] = []
    for line in (raw.strip() for raw in text.splitlines()):
        last = lines[-1] if lines else ""
        runs_on = last and line and last[-1] not in ".:;!?"
        if runs_on and (line[0].islower() or _WRAPPED.search(last)):
            lines[-1] = f"{last} {line}"
        elif line:
            lines.append(line)
    return lines


def _pairs(
    text: str, amounts: Sequence[Amount], periods: Sequence[ParsedPeriod]
) -> list[ParsedPeriod | None]:
    """The period of each amount; None when the sentence leaves it unsaid."""
    places = [(p.start, "P") for p in periods] + [(a.number.start, "A") for a in amounts]
    order = "".join(kind for _, kind in sorted(places)).strip("P")
    if len(amounts) == len(periods) and _IN_TURN.search(text) and order == "A" * len(amounts):
        return list(periods)

    def before(place: int) -> ParsedPeriod | None:
        return next((p for p in reversed(periods) if p.end <= place), None)

    def one(at: int) -> ParsedPeriod | None:
        start, end = amounts[at].number.start, amounts[at].number.end
        after = [p for p in periods if p.start >= end]
        if after and _DIRECTLY.match(text[end : after[0].start]):
            following = [a for a in amounts if a.number.start >= after[0].end]
            # "Q1 2026 Rp5 triliun Q2 2026 Rp6 triliun": the next period belongs to the next amount.
            theirs = following and _ONLY_BLANK.match(text[after[0].end : following[0].number.start])
            if not (theirs and before(start)):
                return after[0]
        if _COMPARED.search(text[:start]):
            return None  # "naik 24% dari Rp13 triliun"
        if at and _BECOMES.search(text[:start]):
            earlier = amounts[
                at - 1
            ].number.start  # "naik dari Rp4 triliun ... menjadi Rp5 triliun"
            return before(earlier if _COMPARED.search(text[:earlier]) else start)
        if before(start):
            return before(start)
        return after[0] if len(after) == 1 and not repeats(after[0]) else None

    return [one(at) for at in range(len(amounts))]


def _alone(period: ParsedPeriod, text: str) -> bool:
    """Whether the words say that the figure covers these three months and no more."""
    return bool(
        _THREE_MONTHS.search(period.text)
        or _ALONE_AFTER.match(text[period.end :])
        or _ALONE_BEFORE.search(text[: period.start])
    )


Verdict = Literal["total", "other", "unclear"]
Measure = tuple[int, int, str]  # start, end, name


def measures_in(text: str) -> list[Measure]:
    return sorted((m.start(), m.end(), name) for name, p in MEASURES for m in p.finditer(text))


def _without_measures(text: str) -> str:
    for start, end, _ in reversed(measures_in(text)):
        text = f"{text[:start]} {text[end:]}"
    return text


class _Reader:
    def __init__(self, passage: Passage) -> None:
        self.passage = passage
        self.company = company_words(passage)
        self.text = normalize_text(passage.text)
        self.year = only_year(passage)
        self.unit: int | None = None
        self.columns: list[tuple[ParsedPeriod, bool]] = []  # of a table, with "three months only"
        self.context: tuple[ParsedPeriod, bool] | None = None  # the one period just spoken of
        self.part = False  # under a heading about segments or plans
        self.part_before = False  # the last sentence was about one
        self.last_measure: str | None = None
        self.reading = Reading()

    def read(self) -> Reading:
        if _FOREIGN.search(self.text):
            self.reading.unclear.append(None)
        for line in _unwrapped(self.text):
            self.unit = heading_unit(line) or self.unit
            periods = self._periods(line)
            numbers = find_numbers(line, [(p.start, p.end) for p in periods])
            if not numbers and not line.endswith((".", "!", "?")):
                self._heading(line, periods)
            elif periods or not self._row(line, numbers):
                for sentence in split_sentences(line):
                    self._sentence(sentence.text)
        return self.reading

    def _periods(self, text: str) -> list[ParsedPeriod]:
        return dated_periods(text, self.year, self.context[0] if self.context else None)

    def _heading(self, line: str, periods: list[ParsedPeriod]) -> None:
        """The head of a table, or the heading of a list."""
        self.part = bool(_PART.search(line))
        found = measures_in(line)
        self.last_measure = found[-1][2] if found and not self.part else None
        if periods:
            mixed = len({p.code for p in periods}) > 1
            # "Kuartal III" in a column next to "9M" means those three months.
            self.columns = [(p, mixed or _alone(p, line)) for p in periods]
        self._remember(line, periods)

    def _remember(self, text: str, periods: list[ParsedPeriod]) -> None:
        if periods:
            one = len({(p.code, p.year) for p in periods}) == 1
            self.context = (periods[0], _alone(periods[0], text)) if one else None

    def _amounts(self, numbers: Sequence[ParsedNumber], text: str) -> tuple[list[Amount], bool]:
        """The amounts of money, and whether another number could be one too."""
        read = [_read_amount(n, text, self.unit) for n in numbers]
        left = [n for n, a in zip(numbers, read, strict=True) if a is None]
        could_be = any(n.unit in (None, "IDR") and abs(n.value) >= _TABLE_FIGURE for n in left)
        return [a for a in read if a is not None], could_be

    def _verdict(self, words: str) -> Verdict:
        """What the words between a measure and its amount make of the amount."""
        if _PART.search(" ".join(words.split()[:3])) or _OTHER.search(_CLAUSE.split(words)[-1]):
            return "other"
        if _PART.search(words) or _DIFFERENCE.search(words) or _SHARE.search(words):
            return "unclear"
        return "total" if self._plain(words) else "unclear"

    def _plain(self, words: str) -> bool:
        found = re.findall(r"[^\W\d_]+", words.lower())
        return all(word in _NEUTRAL or word in self.company for word in found)

    def _led_by(self, before: str) -> Verdict:
        """What the words in front of a measure make of it: "segmen logistik meraih pendapatan"."""
        if _COST.search(before) or _PART.search(_CLAUSE.split(before)[-1]):
            return "other"
        doubt = _PART.search(before) or _SHARE.search(before) or self._others_name(before)
        return "unclear" if doubt else "total"

    def _others_name(self, text: str) -> bool:
        names = (set(m[1].lower().split()) for m in _LISTED.finditer(text))
        return any(not name & self.company for name in names)

    def _add(self, metric: str, period: ParsedPeriod, amount: Amount, alone: bool) -> Stated:
        assert period.year is not None
        return Stated(
            metric=metric,
            period=(period.code, period.year),
            value=amount.value,
            scale=amount.scale,
            source=self.passage.number,
            three_months=alone,
            step=amount.step,
        )

    def _row(self, line: str, numbers: list[ParsedNumber]) -> bool:
        """A row of a table: a label and one amount per column."""
        amounts, could_be = self._amounts(numbers, line)
        if len(amounts) == len(self.columns) + 1 and _NOTE.fullmatch(amounts[0].number.text):
            amounts = amounts[1:]  # the number of a note
        if not amounts or could_be or len(amounts) != len(self.columns):
            return False
        gaps = zip(amounts, amounts[1:], strict=False)
        if any(re.search(r"[^\W\d_]", line[a.number.end : b.number.start]) for a, b in gaps):
            return False
        label = line[: amounts[0].number.start]
        found = measures_in(label)
        if not found:
            if self._verdict(label) != "other":
                self.reading.unclear += [None] * len(amounts)
            return True
        start, end, metric = found[-1]
        verdicts = {self._verdict(label[end:]), self._verdict(label[:start]) if start else "total"}
        if "other" in verdicts or _COST.search(label[:start]):
            return True
        if "unclear" in verdicts or self.part or _LOSS.search(label):
            self.reading.unclear += [metric] * len(amounts)
            return True
        self.reading.figures += [
            self._add(metric, period, amount, alone)
            for (period, alone), amount in zip(self.columns, amounts, strict=True)
        ]
        return True

    def _sentence(self, text: str) -> None:
        periods = self._periods(text)
        numbers = find_numbers(text, [(p.start, p.end) for p in periods])
        amounts, could_be = self._amounts(numbers, text)
        measures = measures_in(text)
        if could_be and measures:
            self.reading.unclear.append(measures[-1][2])
        blank = text
        for found in (*periods, *numbers):
            blank = blank[: found.start] + " " * (found.end - found.start) + blank[found.end :]
        metrics = self._metrics(text, amounts, measures)
        # "Pada kuartal III, pendapatan Rp3 triliun dari total sembilan bulan 2030": with a period
        # of an unknown year in the sentence, no amount is sure of its own.
        dated = sum(not repeats(p) for p in periods)
        unsure = len(find_report_periods(text)) > dated
        read: list[Stated] = []
        last: str | None = None
        for at, (amount, period) in enumerate(
            zip(amounts, _pairs(text, amounts, periods), strict=True)
        ):
            metric, opening, led = metrics[at]
            stop = amounts[at + 1].number.start if at + 1 < len(amounts) else len(text)
            verdict = self._judge(blank, opening, amount, stop, led)
            last = metric if verdict == "total" else None
            if verdict == "other":
                continue
            alone = bool(period) and _alone(period, text)
            if (
                period is None
                and not periods
                and self.context
                and not _COMPARED.search(text[: amount.number.start])
            ):
                # Without a period of its own, the sentence may have changed the subject.
                lead = blank[: amount.number.start] if opening == 0 else blank[:opening]
                if self._plain(_without_measures(lead)):
                    period, alone = self.context
            if unsure or _LOSS.search(text) or verdict == "unclear" or None in (metric, period):
                self.reading.unclear.append(metric)
                continue
            assert metric and period
            read.append(self._add(metric, period, amount, alone))
        # "Rp412,6 miliar pada kuartal III 2026 saja, dibandingkan Rp388,1 miliar pada kuartal III
        # 2025": both cover three months.
        proven = {(f.metric, f.period[0]) for f in read if f.three_months}
        self.reading.figures += [
            replace(f, three_months=True) if (f.metric, f.period[0]) in proven else f for f in read
        ]
        self.part_before = bool(_PART.search(text))
        if not amounts:
            last = measures[-1][2] if measures and not self.part_before else None
        self.last_measure = last
        self._remember(text, periods)

    def _metrics(
        self, text: str, amounts: Sequence[Amount], measures: Sequence[Measure]
    ) -> list[tuple[str | None, int, Verdict]]:
        """For each amount: its measure, where the words about it begin, and what leads to it."""
        if not amounts:
            return []
        first = [m for m in measures if m[1] <= amounts[0].number.start]
        joined = [_AND.fullmatch(text[a[1] : b[0]]) for a, b in zip(first, first[1:], strict=False)]
        # "Pendapatan dan laba bersih mencapai Rp5 triliun dan Rp1 triliun."
        if joined and joined[-1]:
            if all(joined) and len(first) == len(amounts) == len(measures):
                return [(m[2], first[-1][1], self._led_by(text[: first[0][0]])) for m in first]
            return [(None, 0, "unclear") for _ in amounts]
        found: list[tuple[str | None, int, Verdict]] = []
        for at, amount in enumerate(amounts):
            before = [m for m in measures if m[1] <= amount.number.start]
            if before:
                start, end, name = before[-1]
                earlier = [a.number.end for a in amounts[:at] if a.number.end <= start]
                led = self._led_by(text[max(earlier, default=0) : start])
                hers = text[start:end].lower().endswith("nya") and self.part_before
                found.append((name, end, "unclear" if hers and led == "total" else led))
                continue
            after = [m for m in measures if m[0] >= amount.number.end]
            if after and not re.search(r"[,;]\s", text[amount.number.end : after[0][0]]):
                # "Rp1 triliun laba bersih": clear only when no other amount follows.
                only = at + 1 == len(amounts)
                found.append((after[0][2] if only else None, 0, "total" if only else "unclear"))
                continue
            led = "unclear" if self.part_before or self.last_measure is None else "total"
            found.append((self.last_measure, 0, led))
        return found

    def _judge(self, blank: str, opening: int, amount: Amount, stop: int, led: Verdict) -> Verdict:
        words = blank[opening : amount.number.start]
        said = blank[amount.number.end : stop]
        verdicts = {led, self._verdict(words)}
        if _PART.search(_REMARK.split(said)[0]):
            verdicts.add("other")
        if "other" in verdicts:
            return "other"
        if _MORE_THAN.match(said) or _SHARE.search(said) or self._others_name(words):
            verdicts.add("unclear")
        return "unclear" if "unclear" in verdicts or self.part else "total"


def only_year(passage: Passage) -> int | None:
    """The year of a report that names one year only."""
    years = set(re.findall(r"(?<!\d)20\d{2}(?!\d)", f"{passage.title}\n{passage.text}"))
    return int(years.pop()) if len(years) == 1 else None


def amounts_in(text: str, unit: int | None) -> list[Amount]:
    text = normalize_text(text)
    numbers = find_numbers(text, [(p.start, p.end) for p in find_report_periods(text)])
    return [a for n in numbers if (a := _read_amount(n, text, unit)) is not None]


def is_part(text: str, *, start_only: bool = False) -> bool:
    """Words about a segment, a share or a plan; with `start_only` before the next remark."""
    text = _REMARK.split(text)[0] if start_only else text
    return bool(_PART.search(text) or _SHARE.search(text))


def is_difference(text: str, amount: Amount) -> bool:
    """ "naik Rp0,5 triliun", and "lebih dari Rp5 triliun", which is not exact."""
    before, after = text[: amount.number.start], text[amount.number.end :]
    return bool(_DIFFERENCE.search(before) or _MORE_THAN.match(after))


def says_three_months(text: str, period: PeriodKey) -> bool:
    """Whether these words say that the figure covers these three months and no more."""
    named = [p for p in find_report_periods(text) if p.code == period[0]]
    return any(_alone(p, text) for p in named)


def read_report(passage: Passage) -> Reading:
    return _Reader(passage).read()
