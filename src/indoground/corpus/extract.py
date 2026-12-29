"""Text extraction from saved HTML, PDF and JSON sources (SPEC 12).

Every reader returns blocks in reading order: headings, text, and tables. A table is one block with
one row per line and cells separated by " | ", so that chunking can keep it whole.
"""

from __future__ import annotations

import io
import json
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any, Literal

from bs4 import BeautifulSoup, Comment, NavigableString, Tag
from pypdf import PdfReader
from pypdf.errors import PyPdfError

BlockKind = Literal["heading", "text", "table"]

# Never part of the article.
_DROP = (
    "script style noscript template svg iframe nav footer aside button select input textarea"
).split()
_HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
_BLOCK_TAGS = _HEADINGS | set(
    "address article blockquote body caption center dd div dl dt fieldset figcaption figure form "
    "header hr li main ol p pre section table tbody td tfoot th thead tr ul".split()
)
# The article is the smallest element that still holds this share of the page's unlinked words.
_ARTICLE_SHARE = 0.75
# A block that is almost only links is a menu or a "related news" list.
_LINK_SHARE = 0.8
_MAX_CELL_WORDS = 60


class ExtractError(ValueError):
    pass


@dataclass(frozen=True)
class Block:
    kind: BlockKind
    text: str
    page: int | None = None


def _clean(text: str) -> str:
    text = text.replace("\u00ad", "").replace("\u200b", "").replace("\ufeff", "")
    return re.sub(r"\s+", " ", text).strip()


def _words(text: str) -> int:
    return len(text.split())


# --- HTML -----------------------------------------------------------------------------------


def _unlinked_words(node: Tag) -> int:
    linked = sum(_words(a.get_text(" ")) for a in node.find_all("a"))
    return max(0, _words(node.get_text(" ")) - linked)


def _article(soup: BeautifulSoup) -> Tag:
    node = soup.body or soup
    whole = _unlinked_words(node)
    while True:
        children = [child for child in node.find_all(True, recursive=False)]
        best = max(children, key=_unlinked_words, default=None)
        if best is None or best.name in _HEADINGS | {"p", "ul", "ol", "table", "span"}:
            return node
        if _unlinked_words(best) < _ARTICLE_SHARE * whole:
            return node
        node = best


def _table_rows(table: Tag) -> list[list[str]]:
    rows = []
    for row in table.find_all("tr"):
        cells = [_clean(cell.get_text(" ")) for cell in row.find_all(["td", "th"], recursive=False)]
        if any(cells):
            rows.append(cells)
    return rows


def _is_data_table(table: Tag, rows: list[list[str]]) -> bool:
    """Data has several rows and columns of short cells; layout tables hold whole articles."""
    if table.find("table") or len(rows) < 2:
        return False
    wide = sum(len([c for c in row if c]) >= 2 for row in rows)
    longest = max(_words(cell) for row in rows for cell in row)
    return wide * 2 >= len(rows) and longest <= _MAX_CELL_WORDS


class _HtmlWalker:
    def __init__(self) -> None:
        self.blocks: list[Block] = []
        self._parts: list[str] = []
        self._linked = 0

    def flush(self, kind: BlockKind = "text") -> None:
        text = _clean("".join(self._parts))
        linked, self._parts, self._linked = self._linked, [], 0
        if not re.search(r"\w", text):
            return
        if kind == "text" and linked > _LINK_SHARE * _words(text):
            return
        self.blocks.append(Block(kind, text))

    def walk(self, node: Tag, in_link: bool = False) -> None:
        for child in node.children:
            if isinstance(child, Comment):
                continue
            if isinstance(child, NavigableString):
                self._parts.append(str(child))
                self._linked += _words(str(child)) if in_link else 0
            elif isinstance(child, Tag):
                self._tag(child, in_link)

    def _tag(self, tag: Tag, in_link: bool) -> None:
        if tag.name == "br":
            self._parts.append(" ")
            return
        if tag.name == "table":
            rows = _table_rows(tag)
            if _is_data_table(tag, rows):
                self.flush()
                self.blocks.append(Block("table", "\n".join(" | ".join(row) for row in rows)))
                return
        if tag.name in _BLOCK_TAGS:
            self.flush()
            self.walk(tag, in_link)
            self.flush("heading" if tag.name in _HEADINGS else "text")
        else:
            self.walk(tag, in_link or tag.name == "a")


def extract_html(content: bytes | str, selector: str | None = None) -> list[Block]:
    soup = BeautifulSoup(content, "html.parser")
    for tag in soup.find_all(_DROP):
        tag.decompose()
    for tag in soup.find_all(style=re.compile(r"display\s*:\s*none", re.I)):
        tag.decompose()
    if selector:
        roots = soup.select(selector)
        if not roots:
            raise ExtractError(f"nothing on the page matches the selector {selector!r}")
    else:
        roots = [_article(soup)]
    walker = _HtmlWalker()
    for root in roots:
        walker.walk(root)
        walker.flush()
    # The same line twice in a row is a title repeated for screen readers or phones.
    return [b for i, b in enumerate(walker.blocks) if not i or b.text != walker.blocks[i - 1].text]


# --- PDF ------------------------------------------------------------------------------------

_NUMBER = re.compile(r"\(?\d[\d.,]*\)?%?")


def _is_table_line(line: str) -> bool:
    """A statement row ends in two or more figures."""
    return len(_NUMBER.findall(line)) >= 2


# What browsers add to every page when a web page is printed: "12/29/26, 11:45 AM <title>" on top
# and "<address> 1/6" below. Dates follow the browser's language.
_PRINTED_TOP = re.compile(r"\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4},? \d{1,2}[.:]\d{2}(?: [AP]M)?(?!\S)")
_PRINTED_BOTTOM = re.compile(r"https?://\S+ (\d+)/(\d+)")
_ICONS = re.compile(r"[\ue000-\uf8ff]")


def _printed_from_browser(pages: list[list[str]]) -> bool:
    """Every page ends in the address of the web page and "<page>/<pages>"."""
    for number, lines in enumerate(pages, start=1):
        ends = [m for line in lines if (m := _PRINTED_BOTTOM.fullmatch(line))]
        if not any((int(m[1]), int(m[2])) == (number, len(pages)) for m in ends):
            return False
    return bool(pages)


def _without_print_marks(pages: list[list[str]]) -> list[list[str]]:
    """The lines of a printed web page without what the browser and the site repeat."""
    # Menus that stay in view while scrolling are printed on (nearly) all pages.
    seen = Counter(line for lines in pages for line in set(lines))
    repeated = {line for line, count in seen.items() if count > 1 and count * 2 > len(pages)}
    kept = []
    for lines in pages:
        lines = [
            _clean(_ICONS.sub("", line))
            for line in lines
            if line not in repeated
            and not _PRINTED_TOP.match(line)
            and not _PRINTED_BOTTOM.fullmatch(line)
        ]
        kept.append([line for line in lines if line])
    return kept


def extract_pdf(content: bytes) -> list[Block]:
    """One block per page: a table when at least 40% of its lines are rows of figures.

    A statement page is kept as a whole, because its title and column headings say which period
    and currency its figures are in. A web page printed from a browser is prose.
    """
    try:
        reader = PdfReader(io.BytesIO(content))
        pages = [page.extract_text() or "" for page in reader.pages]
    except (PyPdfError, ValueError, KeyError) as exc:
        raise ExtractError(f"cannot read the PDF: {type(exc).__name__}") from exc
    blocks = []
    cleaned = [[line for raw in text.splitlines() if (line := _clean(raw))] for text in pages]
    web_page = _printed_from_browser(cleaned)
    if web_page:
        cleaned = _without_print_marks(cleaned)
    for number, lines in enumerate(cleaned, start=1):
        if not lines:
            continue
        rows = sum(_is_table_line(line) for line in lines)
        if not web_page and rows >= 3 and rows >= 0.4 * len(lines):
            blocks.append(Block("table", "\n".join(lines), number))
        else:
            blocks.append(Block("text", " ".join(lines), number))
    return blocks


# --- JSON -----------------------------------------------------------------------------------


def _quake_text(quake: dict[str, Any]) -> str:
    parts = [
        f"Gempa bumi magnitudo {quake['Magnitude']}",
        f"terjadi pada {quake['Tanggal']} pukul {quake['Jam']}",
        f"lokasi {quake['Lintang']} {quake['Bujur']}, {quake['Wilayah']}",
        f"kedalaman {quake['Kedalaman']}",
    ]
    if quake.get("Potensi"):
        parts.append(str(quake["Potensi"]))
    if quake.get("Dirasakan"):
        parts.append(f"dirasakan (skala MMI): {quake['Dirasakan']}")
    return _clean("; ".join(parts)) + ". Sumber data: BMKG."


def read_bmkg(data: Any) -> list[Block]:
    try:
        quakes = data["Infogempa"]["gempa"]
        quakes = quakes if isinstance(quakes, list) else [quakes]
        return [Block("text", _quake_text(quake)) for quake in quakes]
    except (KeyError, TypeError) as exc:
        raise ExtractError(f"not a BMKG earthquake feed: {exc}") from exc


def read_bps(data: Any) -> list[Block]:
    try:
        title, abstract, date = data["title"], data["abstract"], data.get("rl_date")
    except (KeyError, TypeError) as exc:
        raise ExtractError(f"not a BPS press release: {exc}") from exc
    head = [Block("heading", _clean(str(title)))]
    if date:
        head.append(Block("text", f"Tanggal rilis: {date}"))
    return head + extract_html(str(abstract))


_READERS = {"bmkg_gempa": read_bmkg, "bps_pressrelease": read_bps}


def extract(
    content: bytes, kind: str, selector: str | None = None, reader: str | None = None
) -> list[Block]:
    """Blocks of one saved file. `kind` is what was saved, which for hand-saved pages can differ
    from the type in the source list (a page printed to PDF)."""
    if kind == "pdf":
        return extract_pdf(content)
    if kind == "html":
        return extract_html(content, selector)
    if reader not in _READERS:
        raise ExtractError(f"no reader for this JSON file ({reader})")
    try:
        data = json.loads(content)
    except ValueError as exc:
        raise ExtractError("the file is not valid JSON") from exc
    return _READERS[reader](data)
