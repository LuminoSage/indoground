"""Text extraction and passages (SPEC 12). Pages, companies and figures here are made up."""

from __future__ import annotations

import json

import pytest

from indoground.corpus.chunk import Chunk, ChunkSettings, chunk_source
from indoground.corpus.extract import Block, ExtractError, extract, extract_html, extract_pdf
from indoground.corpus.sources import CorpusSource

SOURCE = CorpusSource(
    id="maju-2030-9m",
    title="Laporan Keuangan Kuartal III 2030",
    publisher="PT Maju Jaya (fiktif)",
    url="https://maju.example.com/laporan",
    type="html",
    period="9M-2030",
    published="2030-10-28",
    license_note="test",
    added_by="code",
)

MENU = "".join(f'<li><a href="/m{n}">Menu nomor {n}</a></li>' for n in range(40))
PAGE = f"""<!doctype html><html><head><title>x</title><style>p {{color: red}}</style></head>
<body><nav><ul>{MENU}</ul></nav>
<div class="wrap"><div class="side"><ul>{MENU}</ul></div>
<div class="main"><form><h1>Laba Maju Jaya naik</h1>
<p>Jakarta, 28 Oktober 2030 &ndash; Laba bersih mencapai <b>Rp1,2 triliun</b>
 pada sembilan bulan pertama 2030.</p>
<script>var p = "jangan ikut";</script>
<p style="display: none">Teks tersembunyi</p>
<table><tr><th>Uraian</th><th>9M 2030</th></tr><tr><td>Pendapatan</td><td>8.450</td></tr></table>
<p>Selengkapnya baca di <a href="/x">halaman ini</a> dan laporan tahunan perseroan.</p>
<ul><li><a href="/b1">Berita lain yang tidak terkait sama sekali</a></li></ul>
</form></div></div><footer>Hak cipta Maju Jaya</footer></body></html>"""


def words(count: int, prefix: str = "kata") -> str:
    return " ".join(f"{prefix}{n}" for n in range(count))


# --- HTML -----------------------------------------------------------------------------------


def test_html_keeps_the_article_and_drops_the_rest() -> None:
    blocks = extract_html(PAGE)
    assert [b.kind for b in blocks] == ["heading", "text", "table", "text"]
    assert blocks[0].text == "Laba Maju Jaya naik"
    assert blocks[1].text == (
        "Jakarta, 28 Oktober 2030 – Laba bersih mencapai Rp1,2 triliun"
        " pada sembilan bulan pertama 2030."
    )
    assert blocks[2].text == "Uraian | 9M 2030\nPendapatan | 8.450"
    text = " ".join(b.text for b in blocks)
    for unwanted in ("Menu", "jangan ikut", "tersembunyi", "Hak cipta", "Berita lain"):
        assert unwanted not in text


def test_layout_table_is_read_as_text() -> None:
    page = f"<table><tr><td>{words(80)}</td><td>{words(5, 'sisi')}</td></tr></table>"
    assert {b.kind for b in extract_html(page + page)} == {"text"}


def test_selector_and_missing_selector() -> None:
    assert [b.text for b in extract_html(PAGE, "h1")] == ["Laba Maju Jaya naik"]
    with pytest.raises(ExtractError, match="selector"):
        extract_html(PAGE, "#tidak-ada")


def test_repeated_line_is_kept_once() -> None:
    assert len(extract_html("<h1>Judul sama</h1><p>Judul sama</p><p>Isi.</p>")) == 2


# --- PDF ------------------------------------------------------------------------------------


def make_pdf(pages: list[list[str]]) -> bytes:
    """A small text PDF, written by hand so the tests need no extra package."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", ""]
    font = "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    kids = []
    for lines in pages:
        shown = " ".join(f"({line}) Tj T*" for line in lines)
        stream = f"BT /F1 10 Tf 12 TL 40 780 Td {shown} ET"
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {len(objects)} 0 R "
            f"/Resources << /Font << /F1 {font} >> >> >>"
        )
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out, offsets = "%PDF-1.4\n", []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n"
    start = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n"
    out += "".join(f"{offset:010d} 00000 n \n" for offset in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n"
    return out.encode("latin-1")


def test_pdf_pages_become_text_or_tables() -> None:
    statement = [
        "PT MAJU JAYA",
        "30 September 2030 2029",
        "Pendapatan 8.450 7.900",
        "Beban 6.100 5.800",
        "Laba 2.350 2.100",
    ]
    blocks = extract_pdf(make_pdf([["Surat pengantar", "tanpa angka"], statement]))
    assert [(b.kind, b.page) for b in blocks] == [("text", 1), ("table", 2)]
    assert blocks[1].text.split("\n") == statement


def printed(number: int, count: int, *lines: str, menu: bool = True) -> list[str]:
    """A page as a browser prints it: the text, the menu of the site, then the print marks."""
    return [
        *lines,
        *(("BERANDA", "Hubungi Kami") if menu else ()),
        "12/29/26, 11:45 AM Laba Maju Jaya naik - Maju Jaya",
        f"https://contoh.example/berita/7 {number}/{count}",
    ]


def test_printed_web_page_loses_print_marks_and_menus() -> None:
    pages = [
        printed(1, 3, "Jakarta, 5 November 2030. Laba 2030 naik 12,5% dari 2029", "menjadi Rp450"),
        printed(2, 3, "miliar pada 9 bulan 2030 dan 2029.", "Naik 3 kali sejak 2027."),
        printed(3, 3, "Hak cipta", menu=False),
    ]
    blocks = extract_pdf(make_pdf(pages))
    assert [b.text for b in blocks] == [
        "Jakarta, 5 November 2030. Laba 2030 naik 12,5% dari 2029 menjadi Rp450",
        "miliar pada 9 bulan 2030 dan 2029. Naik 3 kali sejak 2027.",
        "Hak cipta",
    ]
    assert {b.kind for b in blocks} == {"text"}  # years and percentages do not make it a table


def test_one_printed_page_keeps_its_text() -> None:
    blocks = extract_pdf(make_pdf([printed(1, 1, "Isi berita.")]))
    assert blocks[0].text == "Isi berita. BERANDA Hubungi Kami"


def test_other_documents_keep_repeated_lines_and_addresses() -> None:
    page = ["PT MAJU JAYA", "12/29/26, 11:45 rapat", "https://contoh.example/laporan 1/6", "Isi"]
    blocks = extract_pdf(make_pdf([page, page]))  # the page numbers do not fit this document
    assert [b.text for b in blocks] == [" ".join(page)] * 2


def test_broken_pdf_is_an_extract_error() -> None:
    with pytest.raises(ExtractError):
        extract_pdf(b"bukan pdf")


# --- JSON -----------------------------------------------------------------------------------

QUAKE = {
    "Tanggal": "1 Jan 2030",
    "Jam": "11:03:09 WIB",
    "Lintang": "3.12 LS",
    "Bujur": "127.17 BT",
    "Magnitude": "5.2",
    "Kedalaman": "10 km",
    "Wilayah": "17 km TimurLaut KOTA CONTOH",
    "Dirasakan": "III Contoh",
}


@pytest.mark.parametrize("gempa", [QUAKE, [QUAKE, QUAKE]])
def test_bmkg_feed(gempa: object) -> None:
    raw = json.dumps({"Infogempa": {"gempa": gempa}}).encode()
    blocks = extract(raw, "json", reader="bmkg_gempa")
    assert len(blocks) == (len(gempa) if isinstance(gempa, list) else 1)
    for part in ("magnitudo 5.2", "1 Jan 2030", "11:03:09 WIB", "KOTA CONTOH", "BMKG"):
        assert part in blocks[0].text


def test_bps_release() -> None:
    raw = json.dumps({"title": "Judul", "abstract": "<p>Isi rilis.</p>", "rl_date": "2030-02-05"})
    blocks = extract(raw.encode(), "json", reader="bps_pressrelease")
    assert [b.text for b in blocks] == ["Judul", "Tanggal rilis: 2030-02-05", "Isi rilis."]


@pytest.mark.parametrize(
    ("raw", "reader"), [(b"{", "bmkg_gempa"), (b"{}", "bmkg_gempa"), (b"{}", None)]
)
def test_bad_json_is_an_extract_error(raw: bytes, reader: str | None) -> None:
    with pytest.raises(ExtractError):
        extract(raw, "json", reader=reader)


# --- passages -------------------------------------------------------------------------------


def chunks(*blocks: Block, **settings: int) -> list[Chunk]:
    return chunk_source(SOURCE, list(blocks), ChunkSettings(**settings) if settings else None)


def test_short_document_is_one_passage_with_metadata() -> None:
    (only,) = chunks(Block("heading", "Judul"), Block("text", "Isi pendek."))
    assert only.chunk_id == "maju-2030-9m#001" and only.text == "Judul\nIsi pendek."
    assert (only.period, str(only.published), only.url) == ("9M-2030", "2030-10-28", SOURCE.url)
    assert SOURCE.title in only.search_text() and SOURCE.publisher in only.search_text()
    assert chunks() == []


def test_long_text_overlaps_and_loses_nothing() -> None:
    result = chunks(Block("text", words(1000)))
    assert all(len(c.text.split()) <= 350 for c in result)
    for before, after in zip(result, result[1:], strict=False):
        assert before.text.split()[-50:] == after.text.split()[:50]
    assert {w for c in result for w in c.text.split()} == set(words(1000).split())


def test_text_is_cut_between_sentences() -> None:
    text = " ".join(f"Kalimat {words(18, f's{n}x')} akhir." for n in range(40))
    for chunk in chunks(Block("text", text)):
        assert chunk.text.endswith("akhir.")


def test_table_is_never_cut_when_it_fits() -> None:
    table = "Uraian | 2030 | 2029\n" + "\n".join(
        f"Baris {n} | 1.{n:03d} | 2.{n:03d}" for n in range(60)
    )
    result = chunks(Block("text", words(300)), Block("table", table), Block("text", words(20, "z")))
    holders = [c for c in result if "Baris 0 |" in c.text]
    assert len(holders) == 1 and table in holders[0].text


def test_long_table_is_cut_between_rows_and_repeats_its_header() -> None:
    head = ["PT MAJU JAYA", "Dalam jutaan rupiah", "Uraian 30 September 2030 2029"]
    rows = [f"Pos nomor {n} 1.{n:03d} 2.{n:03d}" for n in range(200)]
    result = chunks(Block("table", "\n".join(head + rows), page=7))
    assert len(result) > 1
    assert all(c.text.split("\n")[:3] == head and c.page == 7 for c in result)
    assert [line for c in result for line in c.text.split("\n")[3:]] == rows


def test_heading_moves_to_the_passage_it_introduces() -> None:
    result = chunks(
        Block("text", words(345)), Block("heading", "Kinerja"), Block("text", words(90, "b"))
    )
    assert result[1].text.startswith("Kinerja\nb0")
