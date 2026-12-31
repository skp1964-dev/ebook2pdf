"""Markdown ingestion via the pure-Python Markdown library."""

from __future__ import annotations

from pathlib import Path

import markdown
from bs4 import BeautifulSoup

from ..model import Book
from .assets import rewrite_images
from .html import chapters_from_soup


def read_markdown(
    path: Path,
    workdir: Path,
    *,
    title: str = "",
    author: str = "",
    cover: Path | None = None,
) -> Book:
    source = path.read_text(encoding="utf-8", errors="replace")
    html = markdown.markdown(
        source,
        extensions=["extra", "fenced_code", "tables", "sane_lists", "toc"],
        output_format="html5",
    )
    soup = BeautifulSoup(html, "lxml")
    assets_dir = workdir / "assets"
    rewrite_images(soup, path.parent, assets_dir)
    fallback = title or path.stem
    chapters = chapters_from_soup(soup, fallback, str(path))
    first_title = chapters[0].title if chapters else ""
    first_label = chapters[0].label if chapters else ""
    book = Book(
        title=title or (first_title if first_title and not first_label else fallback),
        author=author,
        chapters=chapters,
        source_format="markdown",
        source_path=path,
        workdir=workdir,
    )
    if cover and cover.exists():
        book.cover_path = cover
    return book
