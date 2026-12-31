"""Format-specific ingestion entry points."""

from __future__ import annotations

from pathlib import Path

from ..errors import ConversionError
from .calibre import convert_to_epub
from .detect import detect_source, extract_zip
from .epub import read_epub
from .html import read_html
from .markdown import read_markdown
from .text import clean_heading, clean_prose, code_extension, detect_lang

__all__ = [
    "ingest_book",
    "detect_source",
    "code_extension",
    "clean_heading",
    "clean_prose",
    "detect_lang",
]


def ingest_book(
    source: Path | str,
    workdir: Path,
    *,
    title: str = "",
    author: str = "",
    cover: Path | None = None,
    force_repair: bool | None = None,
):
    """Ingest any supported source into the neutral :class:`Book` model."""
    kind = detect_source(source)
    if kind == "zip":
        extracted = extract_zip(Path(source), workdir / "unzipped")
        candidates = sorted(extracted.rglob("*.epub"))
        if candidates:
            return read_epub(candidates[0], workdir, title=title, author=author, cover=cover)
        html = sorted(extracted.rglob("*.html")) + sorted(extracted.rglob("*.htm"))
        if not html:
            raise ConversionError("The zip contains no EPUB or HTML entry point.")
        return read_html(
            extracted, workdir, title=title or Path(source).stem, author=author, cover=cover
        )
    if kind == "epub":
        return read_epub(
            Path(source),
            workdir,
            title=title,
            author=author,
            cover=cover,
            force_repair=force_repair,
        )
    if kind in {"html", "html_dir"}:
        return read_html(
            source if isinstance(source, str) else Path(source),
            workdir,
            title=title,
            author=author,
            cover=cover,
        )
    if kind == "markdown":
        return read_markdown(Path(source), workdir, title=title, author=author, cover=cover)
    if kind == "calibre":
        epub_path = convert_to_epub(Path(source), workdir)
        book = read_epub(
            epub_path,
            workdir,
            title=title,
            author=author,
            cover=cover,
            force_repair=force_repair,
        )
        book.source_format = "calibre-epub"
        book.add_warning(
            "Input was normalised through Calibre; complex original layouts may be simplified."
        )
        return book
    raise ConversionError(f"Unhandled input kind: {kind}")
