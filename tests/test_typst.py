"""Tests for the Typst source exporter (exporters/typst.py)."""

from __future__ import annotations

from pathlib import Path

from ebook2pdf.config import Style
from ebook2pdf.exporters.typst import write_typst
from ebook2pdf.model import Book, Chapter


def _make_book(html: str, title: str = "Test Book", author: str = "Test Author") -> Book:
    return Book(
        title=title,
        author=author,
        chapters=[Chapter(title="Chapter 1", html=html)],
    )


def test_write_typst_basic_structure(tmp_path: Path) -> None:
    """Typst output has par justification, title, and author."""
    book = _make_book("<p>Hello world.</p>")
    output = write_typst(book, tmp_path / "out.typ")
    text = output.read_text(encoding="utf-8")
    assert "#set par(justify: true)" in text
    assert "= Test Book" in text
    assert "_Test Author_" in text
    assert "Hello world." in text


def test_write_typst_escapes_special_characters(tmp_path: Path) -> None:
    """Typst metacharacters are escaped."""
    book = _make_book("<p>#heading $math$ *bold* [link]</p>")
    output = write_typst(book, tmp_path / "out.typ")
    text = output.read_text(encoding="utf-8")
    assert "\\#" in text
    assert "\\$" in text
    assert "\\*" in text
    assert "\\[link\\]" in text


def test_write_typst_bold_italic_code(tmp_path: Path) -> None:
    """Inline formatting maps to Typst markup."""
    book = _make_book("<p><b>bold</b> <i>italic</i> <code>code()</code></p>")
    output = write_typst(book, tmp_path / "out.typ")
    text = output.read_text(encoding="utf-8")
    assert "*bold*" in text
    assert "_italic_" in text
    assert '#raw("code()")' in text


def test_write_typst_links(tmp_path: Path) -> None:
    """Hyperlinks become #link commands."""
    book = _make_book(
        '<p>See <a href="https://example.com">Example</a>.</p>',
    )
    output = write_typst(book, tmp_path / "out.typ")
    text = output.read_text(encoding="utf-8")
    assert '#link("https://example.com")[Example]' in text


def test_write_typst_headings(tmp_path: Path) -> None:
    """Heading tags map to Typst heading levels (h1=level 2+)."""
    book = _make_book("<h2>Content Heading</h2><h3>Sub Heading</h3>")
    output = write_typst(book, tmp_path / "out.typ")
    text = output.read_text(encoding="utf-8")
    assert "== Content Heading" in text
    assert "=== Sub Heading" in text


def test_write_typst_lists(tmp_path: Path) -> None:
    """Bullet and numbered lists become Typst lists."""
    book = _make_book(
        "<ul><li>First</li><li>Second</li></ul><ol><li>One</li><li>Two</li></ol>",
    )
    output = write_typst(book, tmp_path / "out.typ")
    text = output.read_text(encoding="utf-8")
    assert "- First" in text
    assert "- Second" in text
    assert "+ One" in text
    assert "+ Two" in text


def test_write_typst_table(tmp_path: Path) -> None:
    """Tables become #table commands."""
    book = _make_book(
        "<table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>2</td></tr></table>",
    )
    output = write_typst(book, tmp_path / "out.typ")
    text = output.read_text(encoding="utf-8")
    assert "#table(columns:" in text


def test_write_typst_code_block(tmp_path: Path) -> None:
    """Pre/code blocks become #raw with block: true."""
    book = _make_book(
        "<pre><code class=\"language-python\">print('hello')</code></pre>",
    )
    output = write_typst(book, tmp_path / "out.typ")
    text = output.read_text(encoding="utf-8")
    assert "#raw(" in text
    assert "block: true" in text
    assert 'lang: "python"' in text


def test_write_typst_blockquote(tmp_path: Path) -> None:
    """Blockquotes pass through content."""
    book = _make_book("<blockquote><p>Quoted text.</p></blockquote>")
    output = write_typst(book, tmp_path / "out.typ")
    text = output.read_text(encoding="utf-8")
    assert "Quoted text." in text


def test_write_typst_sup_sub(tmp_path: Path) -> None:
    """Superscript and subscript map to Typst commands."""
    book = _make_book("<p>x<sup>2</sup> and H<sub>2</sub>O</p>")
    output = write_typst(book, tmp_path / "out.typ")
    text = output.read_text(encoding="utf-8")
    assert "#super[2]" in text
    assert "#sub[2]" in text


def test_write_typst_multiple_chapters(tmp_path: Path) -> None:
    """Multiple chapters each get a heading."""
    book = Book(
        title="Multi",
        chapters=[
            Chapter(title="Chapter One", html="<p>First.</p>"),
            Chapter(title="Chapter Two", html="<p>Second.</p>"),
        ],
    )
    output = write_typst(book, tmp_path / "out.typ")
    text = output.read_text(encoding="utf-8")
    assert "= Chapter One" in text
    assert "= Chapter Two" in text


def test_write_typst_style_projects_margins_and_centered_title(tmp_path: Path) -> None:
    """A selected style projects page margins and centers the title page."""
    book = _make_book("<p>Hello world.</p>")
    output = write_typst(book, tmp_path / "styled.typ", style=Style.MANNING)
    text = output.read_text(encoding="utf-8")
    assert "#set page(margin: (top: 2.35cm, bottom: 2.35cm, left: 2.0cm, right: 2.0cm))" in text
    assert "#align(center)[= Test Book]" in text
    assert "#align(center)[_Test Author_]" in text


def test_write_typst_left_title_styles_keep_default_alignment(tmp_path: Path) -> None:
    """O'Reilly projects wider margins but leaves the title page left-set."""
    book = _make_book("<p>Hello world.</p>")
    output = write_typst(book, tmp_path / "oreilly.typ", style=Style.OREILLY)
    text = output.read_text(encoding="utf-8")
    assert "#set page(margin: (top: 2.4cm, bottom: 2.4cm, left: 2.1cm, right: 2.1cm))" in text
    assert "#align(center)" not in text
    assert "= Test Book" in text


def test_write_typst_without_style_has_no_page_layout(tmp_path: Path) -> None:
    """Without a style the exporter keeps its historical plain output."""
    book = _make_book("<p>Hello world.</p>")
    output = write_typst(book, tmp_path / "plain.typ")
    text = output.read_text(encoding="utf-8")
    assert "#set page" not in text
    assert "#align" not in text
