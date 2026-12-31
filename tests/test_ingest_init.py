"""Tests for the ingest package entry point (ingest/__init__.py)."""

from __future__ import annotations

from pathlib import Path

import pytest

from ebook2pdf.errors import ConversionError
from ebook2pdf.ingest import ingest_book


def test_ingest_book_markdown(markdown_book: Path, tmp_path: Path) -> None:
    """Ingesting a Markdown file produces a Book with chapters."""
    book = ingest_book(markdown_book, tmp_path / "work")
    assert book.source_format == "markdown"
    assert len(book.chapters) == 1
    assert "Getting Started" in book.chapters[0].title


def test_ingest_book_epub(normal_epub: Path, tmp_path: Path) -> None:
    """Ingesting an EPUB produces a Book with chapters."""
    book = ingest_book(normal_epub, tmp_path / "work")
    assert book.source_format == "epub"
    assert len(book.chapters) >= 2


def test_ingest_book_with_title_author(markdown_book: Path, tmp_path: Path) -> None:
    """Title and author overrides are applied."""
    book = ingest_book(
        markdown_book,
        tmp_path / "work",
        title="Custom Title",
        author="Custom Author",
    )
    assert book.title == "Custom Title"
    assert book.author == "Custom Author"


def test_ingest_book_unknown_type_raises(tmp_path: Path) -> None:
    """An unsupported file type raises an error."""
    from ebook2pdf.errors import UnsupportedFormatError

    unknown = tmp_path / "unknown.xyz"
    unknown.write_text("not a real format")
    with pytest.raises(UnsupportedFormatError, match="Unsupported input"):
        ingest_book(unknown, tmp_path / "work")


def test_ingest_book_nonexistent_raises(tmp_path: Path) -> None:
    """A nonexistent file raises an error."""
    with pytest.raises((ConversionError, FileNotFoundError)):
        ingest_book(tmp_path / "does_not_exist.epub", tmp_path / "work")


def test_ingest_book_calibre_path(monkeypatch, tmp_path: Path) -> None:
    """Calibre-supported format routes through convert_to_epub and read_epub."""
    import ebook2pdf.ingest as ingest_mod

    fake_book = type(
        "FakeBook",
        (),
        {
            "source_format": "calibre-epub",
            "title": "",
            "author": "",
            "publisher": "",
            "language": "",
            "cover_path": None,
            "warnings": [],
            "chapters": [],
            "text": lambda self: "",
            "add_warning": lambda self, msg: None,
        },
    )()

    def fake_convert(path, workdir):
        workdir.mkdir(parents=True, exist_ok=True)
        epub = workdir / "converted.epub"
        epub.write_bytes(b"fake epub")
        return epub

    def fake_read_epub(path, workdir, *, title="", author="", cover=None, force_repair=None):
        return fake_book

    monkeypatch.setattr(ingest_mod, "convert_to_epub", fake_convert)
    monkeypatch.setattr(ingest_mod, "read_epub", fake_read_epub)

    calibre_input = tmp_path / "book.mobi"
    calibre_input.write_bytes(b"fake mobi")
    book = ingest_book(calibre_input, tmp_path / "work")
    assert book is fake_book


def test_ingest_book_zip_with_epub(monkeypatch, tmp_path: Path) -> None:
    """A zip containing an EPUB routes to read_epub."""
    import ebook2pdf.ingest as ingest_mod

    fake_book = type(
        "FakeBook",
        (),
        {
            "source_format": "epub",
            "title": "",
            "author": "",
            "publisher": "",
            "language": "",
            "cover_path": None,
            "warnings": [],
            "chapters": [],
            "text": lambda self: "",
            "add_warning": lambda self, msg: None,
        },
    )()

    def fake_extract(path, target):
        target.mkdir(parents=True, exist_ok=True)
        (target / "book.epub").write_bytes(b"fake epub")
        return target

    def fake_read_epub(path, workdir, *, title="", author="", cover=None, force_repair=None):
        return fake_book

    monkeypatch.setattr(ingest_mod, "extract_zip", fake_extract)
    monkeypatch.setattr(ingest_mod, "read_epub", fake_read_epub)

    zip_path = tmp_path / "book.zip"
    zip_path.write_bytes(b"fake zip")
    book = ingest_book(zip_path, tmp_path / "work")
    assert book is fake_book


def test_ingest_book_zip_with_html(monkeypatch, tmp_path: Path) -> None:
    """A zip containing HTML (no EPUB) routes to read_html."""
    import ebook2pdf.ingest as ingest_mod

    fake_book = type(
        "FakeBook",
        (),
        {
            "source_format": "html",
            "title": "",
            "author": "",
            "publisher": "",
            "language": "",
            "cover_path": None,
            "warnings": [],
            "chapters": [],
            "text": lambda self: "",
            "add_warning": lambda self, msg: None,
        },
    )()

    def fake_extract(path, target):
        target.mkdir(parents=True, exist_ok=True)
        (target / "index.html").write_bytes(b"<html><body>Hi</body></html>")
        return target

    def fake_read_html(source, workdir, *, title="", author="", cover=None):
        return fake_book

    monkeypatch.setattr(ingest_mod, "extract_zip", fake_extract)
    monkeypatch.setattr(ingest_mod, "read_html", fake_read_html)

    zip_path = tmp_path / "book.zip"
    zip_path.write_bytes(b"fake zip")
    book = ingest_book(zip_path, tmp_path / "work")
    assert book is fake_book
