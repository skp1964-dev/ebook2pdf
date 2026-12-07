"""Load a packaged book stylesheet."""

from __future__ import annotations

from importlib.resources import files

from ..config import STYLE_FILES, PageSize, Style


def load_css(style: Style, page_size: PageSize = PageSize.A4) -> str:
    name = STYLE_FILES[style]
    source = files("ebook2pdf").joinpath(f"styles/{name}").read_text(encoding="utf-8")
    return source.replace("size: A4;", f"size: {page_size.value};")
