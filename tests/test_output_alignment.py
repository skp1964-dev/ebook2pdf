from __future__ import annotations

from pathlib import Path
from zipfile import ZipFile

from bs4 import BeautifulSoup

from ebook2pdf.config import Style
from ebook2pdf.exporters.epub import write_epub
from ebook2pdf.exporters.html import write_single_html
from ebook2pdf.exporters.rtf import write_rtf
from ebook2pdf.exporters.typst import write_typst
from ebook2pdf.model import Book, Chapter
from ebook2pdf.render.css import load_css


def _sample_book() -> Book:
    return Book(
        title="Alignment Sample",
        chapters=[
            Chapter(
                title="Chapter One",
                html=(
                    "<h1>Chapter One</h1><p>Body prose to justify.</p>"
                    "<ul><li>List prose.</li></ul>"
                    "<pre><code>print('keep code left')</code></pre>"
                ),
            )
        ],
    )


def test_builtin_pdf_styles_justify_body_text() -> None:
    for style in Style:
        css = load_css(style)
        body_rule = css.split("body {", 1)[1].split("}", 1)[0]
        assert "text-align: justify;" in body_rule


def test_html_and_epub_exports_set_body_alignment(tmp_path: Path) -> None:
    book = _sample_book()
    html_path = write_single_html(book, tmp_path, tmp_path / "sample.html")
    html_soup = BeautifulSoup(html_path.read_text(encoding="utf-8"), "html.parser")
    html_css = html_soup.style.get_text() if html_soup.style else ""
    assert "body { text-align: justify; }" in html_css
    assert "h1, h2, h3, h4, h5, h6, figcaption, pre, code { text-align: left; }" in html_css

    epub_path = write_epub(book, tmp_path, tmp_path / "sample.epub")
    with ZipFile(epub_path) as archive:
        chapter = archive.read("EPUB/text/chapter-0001.xhtml").decode("utf-8")
        css = archive.read("EPUB/styles/ebook2pdf.css").decode("utf-8")
    epub_soup = BeautifulSoup(chapter, "html.parser")
    assert epub_soup.find("link", rel="stylesheet")
    assert "body { text-align: justify; }" in css
    assert "h1, h2, h3, h4, h5, h6, figcaption, pre, code { text-align: left; }" in css


def test_rtf_body_is_justified_and_resets_title_formatting(tmp_path: Path) -> None:
    rtf_path = write_rtf(_sample_book(), tmp_path / "sample.rtf")
    source = rtf_path.read_text(encoding="ascii")

    assert r"\pard\plain\f0\fs24\qj" in source
    assert r"\pard\qj Body prose to justify.\par" in source
    assert r"\pard\qj\fi-360\li720" in source
    assert r"{\pard\f1\fs18\li360" in source


def test_typst_export_sets_justified_paragraphs(tmp_path: Path) -> None:
    typst_path = write_typst(_sample_book(), tmp_path / "sample.typ")
    source = typst_path.read_text(encoding="utf-8")

    assert source.startswith("#set par(justify: true)\n")
