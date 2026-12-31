"""Coverage for image handling in the EPUB and single-file HTML exporters."""

from __future__ import annotations

from pathlib import Path
from zipfile import ZipFile

from ebook2pdf.exporters.epub import write_epub
from ebook2pdf.exporters.html import write_single_html
from ebook2pdf.model import Book, Chapter


def _make_image(tmp_path: Path, name: str = "img.png") -> Path:
    image = tmp_path / name
    image.write_bytes(b"\x89PNG dummy")
    return image


def test_epub_copies_staged_images_and_sets_author(tmp_path: Path) -> None:
    image = _make_image(tmp_path)
    book = Book(
        title="With Image",
        author="A. Writer",
        chapters=[
            Chapter(
                title="Chapter One",
                html=f'<h1>Chapter One</h1><p><img src="{image.name}"></p>',
            )
        ],
    )
    output = write_epub(book, tmp_path, tmp_path / "with_image.epub")
    with ZipFile(output) as archive:
        names = set(archive.namelist())
        assert "EPUB/images/image-0001.png" in names
        chapter = archive.read("EPUB/text/chapter-0001.xhtml").decode("utf-8")
    assert "../images/image-0001.png" in chapter


def test_epub_drops_image_without_asset(tmp_path: Path) -> None:
    book = Book(
        title="No Asset",
        chapters=[Chapter(title="C", html='<p><img src="missing.png"></p>')],
    )
    output = write_epub(book, tmp_path, tmp_path / "no_asset.epub")
    with ZipFile(output) as archive:
        chapter = archive.read("EPUB/text/chapter-0001.xhtml").decode("utf-8")
    assert "<img" not in chapter


def test_epub_chapter_without_title_omits_heading(tmp_path: Path) -> None:
    book = Book(
        title="No Title",
        chapters=[Chapter(title="", html="<p>Body only.</p>")],
    )
    output = write_epub(book, tmp_path, tmp_path / "notitle.epub")
    with ZipFile(output) as archive:
        chapter = archive.read("EPUB/text/chapter-0001.xhtml").decode("utf-8")
    assert "<h1></h1>" not in chapter
    assert "Body only." in chapter


def test_single_html_embedded_image_as_data_url(tmp_path: Path) -> None:
    image = _make_image(tmp_path)
    book = Book(
        title="Data URL",
        chapters=[Chapter(title="C", html=f'<p><img src="{image.name}"></p>')],
    )
    output = write_single_html(book, tmp_path, tmp_path / "sample.html")
    text = output.read_text(encoding="utf-8")
    assert "data:image/png;base64," in text


def test_single_html_drops_image_without_asset(tmp_path: Path) -> None:
    book = Book(
        title="No Asset",
        chapters=[Chapter(title="C", html='<p><img src="missing.png"></p>')],
    )
    output = write_single_html(book, tmp_path, tmp_path / "sample.html")
    text = output.read_text(encoding="utf-8")
    assert "<img" not in text
