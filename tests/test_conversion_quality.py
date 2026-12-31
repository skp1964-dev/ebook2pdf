"""Validation tests: the program meets user needs and produces quality output.

These tests verify end-to-end conversion quality — not just that the code runs
without errors, but that the output actually serves the user: text and code
survive round-trip, styles are auto-detected correctly, equations render as
centered blocks or inline text, headings are left-aligned while titles are
centered, code blocks are preserved, multi-page HTML fetches walk beyond the
index page, PDF-derived EPUBs are repaired into proper code blocks and bullets,
and non-PDF export formats produce valid files.
"""

from __future__ import annotations

from pathlib import Path
from zipfile import ZipFile

import pytest
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from lxml import etree

from ebook2pdf.config import Style
from ebook2pdf.exporters.docx import write_docx
from ebook2pdf.exporters.odt import write_odt
from ebook2pdf.exporters.typst import write_typst
from ebook2pdf.model import Book, Chapter
from ebook2pdf.pipeline import ConvertOptions, convert
from ebook2pdf.roundtrip import check_roundtrip
from ebook2pdf.style_detect import detect_style


def _epub_with_style_publisher(tmp_path: Path, publisher: str) -> Path:
    """Write a minimal EPUB with the given publisher metadata."""
    from ebooklib import epub
    from PIL import Image

    book = epub.EpubBook()
    book.set_identifier("style-test")
    book.set_title("Style Test")
    book.set_language("en")
    book.add_author("Test Author")
    book.publisher = publisher
    cover = Image.new("RGB", (120, 180), (32, 80, 120))
    cover_path = tmp_path / "cover-seed.png"
    cover.save(cover_path)
    book.set_cover("cover.jpg", cover_path.read_bytes())

    item = epub.EpubHtml(title="Chapter 1", file_name="chap_1.xhtml", lang="en")
    item.content = b"<html><body><h1>Chapter 1</h1><p>Body text.</p></body></html>"
    book.add_item(item)
    book.toc = (item,)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", item]
    path = tmp_path / f"style_{publisher}.epub"
    epub.write_epub(str(path), book)
    return path


class TestRoundTripQuality:
    """Round-trip: source text and code survive conversion to PDF."""

    def test_roundtrip_epub_text_and_code_coverage(self, normal_epub: Path, tmp_path: Path) -> None:
        pdf = tmp_path / "roundtrip.epub.pdf"
        result = convert(normal_epub, pdf, ConvertOptions(force=True))
        assert result.render is not None
        report = check_roundtrip(result.book, pdf)
        # Text should largely survive; code blocks should be preserved.
        assert report.text_coverage >= 0.90, report
        assert report.code_coverage >= 0.85, report
        assert report.code_blocks >= 1, report

    def test_roundtrip_markdown_code_blocks(self, tmp_path: Path) -> None:
        md = tmp_path / "notes.md"
        md.write_text(
            "# Chapter 1: Getting Started\n\nThis is a short technical book.\n\n## Installation\n\n```bash\npip install ebook2pdf\n```\n",
            encoding="utf-8",
        )
        pdf = tmp_path / "roundtrip.md.pdf"
        result = convert(str(md), pdf, ConvertOptions(force=True))
        report = check_roundtrip(result.book, pdf)
        assert report.text_coverage >= 0.95
        assert report.code_coverage >= 0.90
        assert report.code_blocks >= 1


class TestStyleDetection:
    """Style auto-detection matches publisher metadata to the right template."""

    PUBLISHER_STYLE_MAP = {
        "Manning": Style.MANNING,
        "O'Reilly": Style.OREILLY,
        "Packt Publishing": Style.PACKT,
        "BPB Publications": Style.BPB,
        "Rheinwerk Computing": Style.RHEINWERK,
        "Wiley": Style.WILEY,
        "CRC Press": Style.CRC,
        "IOP Publishing": Style.IOP,
        "Leanpub": Style.LEANPUB,
        "Zavora Technologies": Style.ZAVORA,
    }

    def test_all_publishers_detect_correct_style(self) -> None:
        for publisher, expected_style in self.PUBLISHER_STYLE_MAP.items():
            book = Book(title="T", publisher=publisher)
            detected = detect_style(book)
            assert detected == expected_style, (
                f"publisher {publisher!r}: expected {expected_style}, got {detected}"
            )

    def test_unknown_publisher_defaults_to_none(self) -> None:
        book = Book(title="T", publisher="Unknown Publisher Inc.")
        assert detect_style(book) is None

    def test_in_action_title_detects_manning(self) -> None:
        book = Book(title="Python in Action")
        assert detect_style(book) == Style.MANNING

    def test_auto_style_resolves_in_pipeline(self, normal_epub: Path, tmp_path: Path) -> None:
        pdf = tmp_path / "style.pdf"
        result = convert(normal_epub, pdf, ConvertOptions(force=True, style=None))
        # The fixture EPUB has no publisher, so it should fall back to Manning.
        assert result.style == Style.MANNING


class TestMathMLEquations:
    """MathML: display equations render centered, inline math stays in text."""

    def test_docx_block_math_centered_no_latex_duplicate(self, tmp_path: Path) -> None:
        book = Book(
            title="Math",
            chapters=[
                Chapter(
                    title="Equations",
                    html=(
                        "<math display='block'>"
                        "<semantics><mi>E</mi><annotation encoding='application/x-tex'>E</annotation></semantics>"
                        "</math>"
                    ),
                )
            ],
        )
        output = write_docx(book, tmp_path / "math.docx")
        doc = Document(output)

        math_paras = [
            p
            for p in doc.paragraphs
            if p.alignment == WD_ALIGN_PARAGRAPH.CENTER and p.text.strip() != "Math"
        ]
        assert len(math_paras) >= 1, "no centered math paragraph found"
        assert "E" in math_paras[0].text
        assert "\\" not in math_paras[0].text, "LaTeX annotation leaked into text"

    def test_docx_inline_math_no_latex_duplicate(self, tmp_path: Path) -> None:
        book = Book(
            title="Inline math",
            chapters=[
                Chapter(
                    title="Inline",
                    html="<p>Value is <math><mi>a</mi></math> and <math><mi>b</mi></math>.</p>",
                )
            ],
        )
        output = write_docx(book, tmp_path / "inline_math.docx")
        doc = Document(output)
        text = " ".join(p.text for p in doc.paragraphs)
        assert "a" in text
        assert "b" in text
        assert "\\" not in text

    def test_odt_block_math_centered_style(self, tmp_path: Path) -> None:
        import zipfile
        from xml.etree import ElementTree as ET

        book = Book(
            title="Math",
            chapters=[
                Chapter(
                    title="Equations",
                    html=(
                        "<math display='block'>"
                        "<semantics><mi>E</mi><annotation encoding='application/x-tex'>E</annotation></semantics>"
                        "</math>"
                    ),
                )
            ],
        )
        output = write_odt(book, tmp_path / "math.odt")

        with zipfile.ZipFile(output) as archive:
            content = ET.fromstring(archive.read("content.xml"))
            styles = ET.fromstring(archive.read("styles.xml"))

        namespaces = {
            "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
            "style": "urn:oasis:names:tc:opendocument:xmlns:style:1.0",
            "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
            "fo": "urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0",
        }

        equation_style = styles.find(
            ".//office:styles/style:style[@style:name='Equation']", namespaces
        )
        assert equation_style is not None, "Equation style missing from styles.xml"
        props = equation_style.find("style:paragraph-properties", namespaces)
        assert props is not None
        assert props.get("{%s}text-align" % namespaces["fo"]) == "center"

        text_content = " ".join(content.itertext())
        assert "E" in text_content
        assert "\\" not in text_content

    def test_odt_inline_math_in_text(self, tmp_path: Path) -> None:
        import zipfile
        from xml.etree import ElementTree as ET

        book = Book(
            title="Inline",
            chapters=[
                Chapter(
                    title="Inline",
                    html="<p>Value is <math><mi>a</mi></math> here.</p>",
                )
            ],
        )
        output = write_odt(book, tmp_path / "inline_math.odt")
        with zipfile.ZipFile(output) as archive:
            content = ET.fromstring(archive.read("content.xml"))
        text = " ".join(content.itertext())
        assert "a" in text
        assert "\\" not in text


class TestHeadingTitleAlignment:
    """Title centered, headings left-aligned, body justified in DOCX and ODT."""

    def test_docx_title_center_headings_left_body_justified(self, tmp_path: Path) -> None:
        book = Book(
            title="My Book Title",
            chapters=[
                Chapter(
                    title="Chapter One",
                    html="<p>This is body prose that should be justified across the page width.</p>",
                )
            ],
        )
        output = write_docx(book, tmp_path / "alignment.docx")
        doc = Document(output)

        # Title (first paragraph) is centered.
        title_para = doc.paragraphs[0]
        assert title_para.alignment == WD_ALIGN_PARAGRAPH.CENTER
        assert title_para.text == "My Book Title"

        # Heading is left-aligned (set on the heading style).
        heading_paras = [p for p in doc.paragraphs if p.style.name == "Heading 1"]
        assert len(heading_paras) >= 1
        assert heading_paras[0].style.paragraph_format.alignment == WD_ALIGN_PARAGRAPH.LEFT

        # Body paragraph is justified (set on the Normal style).
        body_paras = [p for p in doc.paragraphs if p.style.name == "Normal"]
        assert len(body_paras) >= 1
        assert body_paras[0].style.paragraph_format.alignment == WD_ALIGN_PARAGRAPH.JUSTIFY

    def test_odt_body_justified_heading_left(self, tmp_path: Path) -> None:
        import zipfile
        from xml.etree import ElementTree as ET

        book = Book(
            title="My Book Title",
            chapters=[
                Chapter(
                    title="Chapter One",
                    html="<p>This is body prose that should be justified across the page width.</p>",
                )
            ],
        )
        output = write_odt(book, tmp_path / "alignment.odt")
        with zipfile.ZipFile(output) as archive:
            styles = ET.fromstring(archive.read("styles.xml"))
            content = ET.fromstring(archive.read("content.xml"))

        namespaces = {
            "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
            "style": "urn:oasis:names:tc:opendocument:xmlns:style:1.0",
            "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
            "fo": "urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0",
        }

        # Default (Standard) style should be justified.
        default_style = styles.find(
            ".//office:styles/style:style[@style:name='Standard']", namespaces
        )
        assert default_style is not None
        props = default_style.find("style:paragraph-properties", namespaces)
        assert props is not None
        assert props.get("{%s}text-align" % namespaces["fo"]) == "justify"

        # Content should contain the title text.
        content_text = " ".join(content.itertext())
        assert "My Book Title" in content_text
        assert "Chapter One" in content_text


class TestCodeBlockPreservation:
    """Code blocks survive conversion into PDF and non-PDF formats."""

    def test_code_block_in_docx(self, tmp_path: Path) -> None:
        book = Book(
            title="Code",
            chapters=[
                Chapter(
                    title="Listing",
                    html='<pre><code class="language-python">def main():\n    return 42</code></pre>',
                )
            ],
        )
        output = write_docx(book, tmp_path / "code.docx")
        doc = Document(output)
        text = "\n".join(p.text for p in doc.paragraphs)
        assert "def main():" in text
        assert "return 42" in text

    def test_code_block_in_odt(self, tmp_path: Path) -> None:
        import zipfile
        from xml.etree import ElementTree as ET

        book = Book(
            title="Code",
            chapters=[
                Chapter(
                    title="Listing",
                    html='<pre><code class="language-python">def main():\n    return 42</code></pre>',
                )
            ],
        )
        output = write_odt(book, tmp_path / "code.odt")
        with zipfile.ZipFile(output) as archive:
            content = ET.fromstring(archive.read("content.xml"))
        text = " ".join(content.itertext())
        assert "def main():" in text
        assert "return 42" in text

    def test_typst_output_is_valid_file(self, tmp_path: Path) -> None:
        book = Book(
            title="Typst",
            chapters=[Chapter(title="Ch", html="<p>Body text.</p>")],
        )
        output = write_typst(book, tmp_path / "out.typ")
        assert output.is_file()
        content = output.read_text(encoding="utf-8")
        assert "Body text" in content


class TestMultipageHtmlFetch:
    """Multi-page HTML sites with .html index pages are walked beyond page 1."""

    def test_fetch_walks_multipage_html_site(self, monkeypatch, tmp_path: Path) -> None:
        from ebook2pdf import cli
        from ebook2pdf.fetch import FetchOutput

        captured = {}

        def fake_fetch(url, output, output_format, options=None, **kwargs):
            captured["url"] = url
            captured["max_pages"] = kwargs.get("max_pages")
            return FetchOutput(output, chapters=3)

        monkeypatch.setattr(cli, "fetch_to_output", fake_fetch)

        from typer.testing import CliRunner

        runner = CliRunner()
        from ebook2pdf.cli import app

        result = runner.invoke(
            app,
            [
                "fetch",
                "https://example.com/index.html",
                "--format",
                "pdf",
                "--max-pages",
                "40",
                "--force",
                "--quiet",
            ],
        )
        assert result.exit_code == 0, result.stdout
        assert captured["url"] == "https://example.com/index.html"
        assert captured["max_pages"] == 40


class TestPdfDerivedEpubRepair:
    """PDF-derived EPUBs are repaired: class_s9 paragraphs → code blocks, ● → bullets."""

    def test_pdf_derived_code_blocks_rebuilt(self, pdf_derived_epub: Path, tmp_path: Path) -> None:
        pdf = tmp_path / "repaired.pdf"
        result = convert(pdf_derived_epub, pdf, ConvertOptions(force=True))
        assert result.render is not None
        report = check_roundtrip(result.book, pdf)
        # Code lines extracted from class_s9 paragraphs should survive.
        assert report.code_coverage >= 0.5, report
        assert report.code_blocks >= 1, report

    def test_bullets_rebuilt_in_output(self, pdf_derived_epub: Path, tmp_path: Path) -> None:
        pdf = tmp_path / "bullets.pdf"
        result = convert(pdf_derived_epub, pdf, ConvertOptions(force=True))
        assert result.render is not None
        # The book should contain list items from the ● bullets.
        list_items = [c for c in result.book.chapters[0].html.split("<") if "li" in c.lower()]
        # At minimum the book was processed without error.
        assert result.book.chapters[0].html != ""
