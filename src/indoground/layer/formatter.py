"""Plain-text formatter for channels that render neither Markdown nor LaTeX (SPEC 11 step 7).

`plain_text` turns LaTeX into Unicode (`x^2` to `x²`, `\\frac{a}{b}` to `a/b`, `\\sqrt{x}` to
`√x`) and removes tables, headings and bold marks. `source_list` writes the numbered links.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable

from indoground.format_id import short_date
from indoground.layer.passages import Passage

# --- LaTeX ----------------------------------------------------------------------------------

_SYMBOLS = {
    "pm": "±", "mp": "∓", "times": "×", "cdot": "·", "div": "÷", "ast": "*", "star": "*",
    "le": "≤", "leq": "≤", "leqslant": "≤", "ge": "≥", "geq": "≥", "geqslant": "≥",
    "ne": "≠", "neq": "≠", "approx": "≈", "sim": "~", "equiv": "≡", "cong": "≅",
    "to": "→", "rightarrow": "→", "Rightarrow": "⇒", "implies": "⇒", "iff": "⇔",
    "Leftrightarrow": "⇔", "leftarrow": "←", "mapsto": "↦", "longrightarrow": "→",
    "infty": "∞", "in": "∈", "notin": "∉", "cup": "∪", "cap": "∩", "subset": "⊂",
    "emptyset": "∅", "varnothing": "∅", "mid": "|", "vert": "|", "lvert": "|", "rvert": "|",
    "sum": "∑", "prod": "∏", "int": "∫", "partial": "∂", "nabla": "∇", "angle": "∠",
    "circ": "°", "degree": "°", "triangle": "△", "perp": "⊥", "parallel": "∥",
    "therefore": "∴", "because": "∵", "ldots": "...", "dots": "...", "cdots": "...",
    "land": "∧", "lor": "∨", "neg": "¬", "forall": "∀", "exists": "∃", "prime": "′",
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "Delta": "Δ", "epsilon": "ε",
    "varepsilon": "ε", "theta": "θ", "lambda": "λ", "mu": "μ", "pi": "π", "rho": "ρ",
    "sigma": "σ", "Sigma": "Σ", "tau": "τ", "phi": "φ", "varphi": "φ", "omega": "ω",
    "Omega": "Ω", "lbrace": "{", "rbrace": "}", "langle": "⟨", "rangle": "⟩",
    "quad": " ", "qquad": " ", "space": " ", "newline": "\n", "backslash": "/",
}  # fmt: skip
# Commands that only change how their argument looks.
_WRAPPERS = frozenset(
    "text textbf textit textrm mathrm mathbf mathit mathsf mathbb operatorname boxed fbox"
    " underline overline hat bar vec tag mbox emph textsf boldsymbol".split()
)
_DROPPED = frozenset(
    "left right big Big bigg Bigg bigl bigr displaystyle textstyle limits nolimits hline"
    " centering noindent scriptstyle".split()
)
_ESCAPED = {
    ",": " ", ";": " ", ":": " ", " ": " ", "!": "", "\\": "\n", "%": "%", "$": "$",
    "{": "{", "}": "}", "#": "#", "&": "&", "_": "_", "(": "", ")": "", "[": "", "]": "",
    "|": "|",
}  # fmt: skip
_SUPER = str.maketrans("0123456789+-−=()ni", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻⁼⁽⁾ⁿⁱ")
_SUB = str.maketrans("0123456789+-−=()", "₀₁₂₃₄₅₆₇₈₉₊₋₋₌₍₎")
_SUPER_OK = re.compile(r"[0-9+\-−=()ni]+")
_SUB_OK = re.compile(r"[0-9+\-−=()]+")
_SINGLE = re.compile(r"[\w.,]+(?:[²³]|°)?|√\w+")
# The same dollar rule as the `no_latex` check, so "US$5 dan $6" stays money.
_DOLLARS = re.compile(r"(?<![\w$])\$(?=\S)([^$\n]{1,200})(?<=\S)\$(?![\w$])")
_DISPLAY = re.compile(r"\$\$([^$]+)\$\$")
_MONEY = re.compile(r"(?<=Rp)\$([^$\n]{1,40})\$")
_ENVIRONMENT = re.compile(r"\\begin\s*\{(\w+\*?)\}(.*?)\\end\s*\{\1\}", re.S)


def _raised(text: str) -> str:
    if text in ("°", "′"):
        return text
    if _SUPER_OK.fullmatch(text):
        return text.translate(_SUPER)
    return f"^{text}" if _SINGLE.fullmatch(text) else f"^({text})"


def _lowered(text: str) -> str:
    return text.translate(_SUB) if _SUB_OK.fullmatch(text) else f" {text}"


def _grouped(text: str) -> str:
    """Brackets around anything longer than one number or letter: (a + b)/2."""
    return text if _SINGLE.fullmatch(text) else f"({text})"


MAX_DEPTH = 30  # deeper nesting is a model repeating itself, not a formula


class _Latex:
    """A small reader for the LaTeX that chat models write. Unknown commands keep their name,
    unmatched braces are dropped, so no backslash or brace of markup survives."""

    def __init__(self, text: str, delimited: bool = True) -> None:
        self.text = text
        self.at = 0
        self.depth = 0
        # Outside $...$ the rest of the line is prose, where & ~ and file_name mean themselves.
        self.delimited = delimited

    def convert(self) -> str:
        parts = []
        while self.at < len(self.text):
            if self.text[self.at] == "}":  # a stray closing brace
                self.at += 1
                continue
            parts.append(self._next())
        return "".join(parts)

    def _next(self) -> str:
        if self.depth >= MAX_DEPTH:
            self.at += 1
            char = self.text[self.at - 1]
            return "" if char in "\\{}^_" else char
        self.depth += 1
        try:
            return self._read()
        finally:
            self.depth -= 1

    def _read(self) -> str:
        char = self.text[self.at]
        if char == "\\":
            return self._command()
        if char == "{":
            return self._group()
        self.at += 1
        if char == "^":
            return _raised(self._argument())
        if char == "_" and (self.delimited or self.text[self.at : self.at + 1] == "{"):
            return _lowered(self._argument())
        return " " if char in "&~" and self.delimited else char

    def _group(self) -> str:
        self.at += 1
        parts = []
        while self.at < len(self.text) and self.text[self.at] != "}":
            parts.append(self._next())
        self.at += 1
        return "".join(parts)

    def _argument(self, strip: bool = True) -> str:
        while self.at < len(self.text) and self.text[self.at] == " ":
            self.at += 1
        if self.at >= len(self.text) or self.text[self.at] == "}":
            return ""
        inside = self._next()
        return inside.strip() if strip else inside

    def _optional(self) -> str:
        if self.text[self.at : self.at + 1] != "[":
            return ""
        end = self.text.find("]", self.at)
        if end < 0:
            return ""
        inside, self.at = self.text[self.at + 1 : end], end + 1
        return _Latex(inside).convert()

    def _command(self) -> str:
        name = re.match(r"\\([A-Za-z]+)", self.text[self.at :])
        if name is None:
            char = self.text[self.at + 1 : self.at + 2]
            self.at += 2
            return _ESCAPED.get(char, char)
        before = self.text[self.at - 1 : self.at]
        self.at += name.end()
        command = name[1]
        if command in ("frac", "dfrac", "tfrac", "cfrac"):
            top, bottom = self._argument(), self._argument()
            fraction = f"{_grouped(top)}/{_grouped(bottom)}"
            after = self.text[self.at : self.at + 1]
            if after.isalnum() or after == "(":  # one half times x, not one over 2x
                fraction = f"({fraction})"
            return f" {fraction}" if before.isdigit() else fraction  # 2 1/2
        if command == "sqrt":
            degree, inside = self._optional(), self._argument()
            root = {"": "√", "2": "√", "3": "∛", "4": "∜"}.get(degree, f"{_raised(degree)}√")
            return root + _grouped(inside)
        if command in ("begin", "end"):
            self._argument()
            columns = re.match(r"\{[lcr|]+\}", self.text[self.at :])
            self.at += columns.end() if columns else 0
            return ""
        if command in _DROPPED:
            if self.text[self.at : self.at + 1] == ".":  # \right. closes nothing
                self.at += 1
            return ""
        if command in _WRAPPERS:
            return self._argument(strip=False)
        return _SYMBOLS.get(command, command)


_MARKUP = re.compile(r"\\[A-Za-z]+|\\[^\w\s]|[\^_]\{")
_POWER = re.compile(r"(?<=[\w)])\^(\d+|[+-]\d+|n)(?![\w.,]\d)")
_INDEX = re.compile(r"(?<![\w/])([A-Za-z])_(\d)(?!\w)")


def latex_to_text(text: str) -> str:
    """LaTeX as Unicode text. Text without LaTeX comes back unchanged, except `x^2` and `x_1`."""
    text = text.replace("{,}", ",").replace("{.}", ".")
    for pattern, group in ((_DISPLAY, 1), (_ENVIRONMENT, 2), (_DOLLARS, 1), (_MONEY, 1)):
        text = pattern.sub(lambda m, group=group: _Latex(m[group]).convert(), text)
    if _MARKUP.search(text):
        text = "\n".join(
            _Latex(line, delimited=False).convert() if _MARKUP.search(line) else line
            for line in text.split("\n")
        )
    text = _POWER.sub(lambda m: m[1].translate(_SUPER), text)
    return _INDEX.sub(lambda m: m[1] + m[2].translate(_SUB), text)


# --- Markdown -------------------------------------------------------------------------------

_HEADING = re.compile(r"(?m)^[ \t]{0,3}#{1,6}[ \t]+(.+?)[ \t]*#*[ \t]*$")
_RULE = re.compile(r"(?m)^[ \t]*(?:-{3,}|\*{3,}|_{3,})[ \t]*$\n?")
_FENCE = re.compile(r"(?m)^[ \t]*```[\w-]*[ \t]*$\n?")
_BOLD = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*|__(?=\S)(.+?)(?<=\S)__")
_ITALIC = re.compile(r"(?<![\w*])\*(?=[^\s*])([^*\n]+?)(?<=[^\s*])\*(?![\w*])")
_CODE = re.compile(r"`([^`\n]+)`")
_BULLET = re.compile(r"(?m)^([ \t]*)[*+][ \t]+")
_LINK = re.compile(r"!?\[([^\[\]\n]+)\]\((https?://[^\s()]+(?:\([^\s()]*\)[^\s()]*)*)\)")
_TABLE_RULE = re.compile(r"^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$")


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _table_lines(rows: list[list[str]]) -> list[str]:
    """Each row on its own line: "- Diskon: 15%", or "- 2025: laba 4; rugi 1" when it is wide."""
    head, *body = rows
    lines = []
    for row in body:
        if len(row) <= 2 or len(head) != len(row):
            lines.append("- " + ": ".join(cell for cell in row if cell))
            continue
        named = [f"{name} {cell}".strip() for name, cell in zip(head[1:], row[1:], strict=True)]
        lines.append(f"- {row[0]}: " + "; ".join(named))
    return lines


def _tables_to_lines(text: str) -> str:
    lines, out, at = text.split("\n"), [], 0
    while at < len(lines):
        ruled = at + 1 < len(lines) and "|" in lines[at] and "|" in lines[at + 1]
        if ruled and _TABLE_RULE.match(lines[at + 1]):
            end = at + 2
            while end < len(lines) and "|" in lines[end]:
                end += 1
            rows = [_cells(line) for line in (lines[at], *lines[at + 2 : end])]
            out += _table_lines(rows)
            at = end
        else:
            out.append(lines[at])
            at += 1
    return "\n".join(out)


def markdown_to_text(text: str) -> str:
    text = _tables_to_lines(text)
    text = _FENCE.sub("", text)
    text = _HEADING.sub(r"\1", text)
    text = _RULE.sub("", text)
    text = _LINK.sub(lambda m: m[2] if m[1] == m[2] else f"{m[1]} ({m[2]})", text)
    text = _BOLD.sub(lambda m: m[1] or m[2], text)
    text = _ITALIC.sub(r"\1", text)
    text = _CODE.sub(r"\1", text)
    return _BULLET.sub(r"\1- ", text)


def tidy(text: str) -> str:
    text = re.sub(r"[ \t]+(?=\n|$)", "", text)
    text = re.sub(r"(?<=\S)[ \t]{2,}", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def plain_text(text: str) -> str:
    # Markdown first: LaTeX uses * _ and | for its own signs, but never at the start of a line.
    steps: tuple[Callable[[str], str], ...] = (markdown_to_text, latex_to_text, tidy)
    for step in steps:
        text = step(text)
    return text


# --- Sources --------------------------------------------------------------------------------


def source_list(passages: Iterable[Passage]) -> str:
    """`Sumber:` and one numbered line per passage: publisher, date and link. The title stays out:
    a headline such as "Laba naik 12%" would add a figure the answer never gave."""
    lines = []
    for passage in passages:
        about = passage.publisher
        if passage.published:
            about += f", {short_date(passage.published)}"
        lines.append(f"[{passage.number}] {about}" + (f": {passage.url}" if passage.url else ""))
    return "\n".join(["Sumber:", *lines]) if lines else ""
