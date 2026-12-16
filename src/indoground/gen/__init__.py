"""Code generators for computed and synthetic benchmark items.

`GENERATORS` maps the name used by `indoground data generate --category` to the generator's
module path (stored as `provenance.generator`) and its `generate()` function.
"""

from __future__ import annotations

from collections.abc import Callable

from indoground.gen import format as format_gen
from indoground.gen import periode_synthetic, waktu
from indoground.schema import Item

GENERATORS: dict[str, tuple[str, Callable[[], list[Item]]]] = {
    "waktu": (waktu.GENERATOR, waktu.generate),
    "format": (format_gen.GENERATOR, format_gen.generate),
    "periode": (periode_synthetic.GENERATOR, periode_synthetic.generate),
}
