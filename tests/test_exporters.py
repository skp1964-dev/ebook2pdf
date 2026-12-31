from __future__ import annotations

import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from docx import Document

from ebook2pdf.exporters.docx import write_docx
from ebook2pdf.exporters.odt import MIMETYPE, write_odt
from ebook2pdf.model import Book, Chapter


def test_docx_preserves_list_item_inline_content_and_nested_lists(tmp_path: Path) -> None:
    book = Book(
        title="List test",
        chapters=[
            Chapter(
                title="Lists",
                html=(
                    "<ul>"
                    "<li>Parent <strong>bold</strong>"
                    "<ul><li>Nested <em>item</em></li></ul></li>"
                    "<li>Second <code>item</code></li>"
                    "</ul>"
                ),
            )
        ],
    )
    output = write_docx(book, tmp_path / "lists.docx")

    paragraphs = Document(output).paragraphs
    assert [paragraph.text for paragraph in paragraphs] == [
        "List test",
        "Lists",
        "Parent bold",
        "Nested item",
        "Second item",
    ]
    assert paragraphs[2].style.name == "List Bullet"
    assert paragraphs[3].style.name == "List Bullet 2"
    assert paragraphs[4].style.name == "List Bullet"
    assert paragraphs[2].runs[1].bold
    assert paragraphs[3].runs[1].italic
    assert paragraphs[4].runs[1].font.name == "Liberation Mono"


def test_odt_has_valid_mimetype_first_and_well_formed_content(tmp_path: Path) -> None:
    book = Book(
        title="ODT test",
        chapters=[Chapter(title="Chapter", html="<p>Valid content.</p>")],
    )
    output = write_odt(book, tmp_path / "valid.odt")

    with zipfile.ZipFile(output) as archive:
        entries = archive.infolist()
        assert entries[0].filename == "mimetype"
        assert entries[0].compress_type == zipfile.ZIP_STORED
        assert archive.read("mimetype").decode("ascii") == MIMETYPE
        assert {
            "content.xml",
            "styles.xml",
            "meta.xml",
            "META-INF/manifest.xml",
        }.issubset(archive.namelist())
        content = ET.fromstring(archive.read("content.xml"))

    text = " ".join(content.itertext())
    assert "ODT test" in text
    assert "Valid content." in text


def test_odt_blockquote_has_indented_italic_style(tmp_path: Path) -> None:
    book = Book(
        title="Blockquote test",
        chapters=[Chapter(title="Quotes", html="<blockquote>A quoted passage.</blockquote>")],
    )
    output = write_odt(book, tmp_path / "blockquote.odt")
    namespaces = {
        "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
        "style": "urn:oasis:names:tc:opendocument:xmlns:style:1.0",
        "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
        "fo": "urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0",
    }

    with zipfile.ZipFile(output) as archive:
        content = ET.fromstring(archive.read("content.xml"))
        styles = ET.fromstring(archive.read("styles.xml"))

    quote = content.find(".//text:p[@text:style-name='BlockQuote']", namespaces)
    assert quote is not None
    style = styles.find(
        ".//office:styles/style:style[@style:name='BlockQuote']", namespaces
    )
    assert style is not None
    paragraph_properties = style.find("style:paragraph-properties", namespaces)
    text_properties = style.find("style:text-properties", namespaces)
    assert paragraph_properties is not None
    assert text_properties is not None
    assert paragraph_properties.get("{%s}margin-left" % namespaces["fo"]) == "0.3in"
    assert paragraph_properties.get("{%s}margin-right" % namespaces["fo"]) == "0.2in"
    assert text_properties.get("{%s}font-style" % namespaces["fo"]) == "italic"


def test_docx_renders_block_math_as_centered_equation(tmp_path: Path) -> None:
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    book = Book(
        title="Math test",
        chapters=[
            Chapter(
                title="Equations",
                html=(
                    "<math display='block'>"
                    "<semantics><mi>x</mi><annotation encoding='application/x-tex'>x</annotation></semantics>"
                    "</math>"
                ),
            )
        ],
    )
    output = write_docx(book, tmp_path / "math.docx")
    doc = Document(output)

    math_paras = [
        p for p in doc.paragraphs
        if p.alignment == WD_ALIGN_PARAGRAPH.CENTER
        and p.text.strip() != "Math test"
    ]
    assert len(math_paras) >= 1
    assert "x" in math_paras[0].text
    # LaTeX annotation duplicate must not appear
    assert "\\" not in math_paras[0].text


def test_docx_handles_inline_math_without_latex_duplicate(tmp_path: Path) -> None:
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
    assert "\\" not in text  # no LaTeX annotation leaks


def test_odt_renders_block_math_as_centered_equation(tmp_path: Path) -> None:
    import zipfile
    from xml.etree import ElementTree as ET

    book = Book(
        title="Math test",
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

    # Equation style exists and is centred
    equation_style = styles.find(
        ".//office:styles/style:style[@style:name='Equation']", namespaces
    )
    assert equation_style is not None
    paragraph_properties = equation_style.find("style:paragraph-properties", namespaces)
    assert paragraph_properties is not None
    assert paragraph_properties.get("{%s}text-align" % namespaces["fo"]) == "center"

    # Content contains the math text
    text = " ".join(content.itertext())
    assert "E" in text
    # LaTeX annotation duplicate must not appear
    assert "\\" not in text


def test_odt_preserves_all_markers_in_multi_chapter_book(tmp_path: Path) -> None:
    paragraph = (
        "This deliberately long paragraph checks that ODT export and office "
        "rendering preserve content across page boundaries. "
    ) * 8
    expected_markers = [
        f"E2PDF-C{chapter:02}-P{page:02}"
        for chapter in range(1, 9)
        for page in range(1, 13)
    ]
    book = Book(
        title="Multipage ODT test",
        chapters=[
            Chapter(
                title=f"Chapter {chapter:02}",
                html="".join(
                    f"<p>{marker} {paragraph}</p>"
                    for marker in expected_markers[(chapter - 1) * 12 : chapter * 12]
                ),
            )
            for chapter in range(1, 9)
        ],
    )
    output = write_odt(book, tmp_path / "multipage.odt")

    with zipfile.ZipFile(output) as archive:
        content = ET.fromstring(archive.read("content.xml"))

    text = " ".join(content.itertext())
    assert all(marker in text for marker in expected_markers)
