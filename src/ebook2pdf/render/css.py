"""Load the packaged Manning or O'Reilly stylesheet."""

from __future__ import annotations

from importlib.resources import files

from ..config import PageSize, Style


def load_css(style: Style, page_size: PageSize = PageSize.A4) -> str:
    name = "manning.css" if style == Style.MANNING else "oreilly.css"
    source = files("ebook2pdf").joinpath(f"styles/{name}").read_text(encoding="utf-8")
    return source.replace("size: A4;", f"size: {page_size.value};")
