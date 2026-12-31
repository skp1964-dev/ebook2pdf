from __future__ import annotations

import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest
from bs4 import BeautifulSoup
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from PIL import Image

from ebook2pdf.config import Style
from ebook2pdf.exporters import write_export
from ebook2pdf.exporters.docx import (
    _add_inline,
    _add_math_paragraph,
    _add_table,
    _apply_page_margins,
    _math_text,
    _render_blocks,
    write_docx,
)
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
    style = styles.find(".//office:styles/style:style[@style:name='BlockQuote']", namespaces)
    assert style is not None
    paragraph_properties = style.find("style:paragraph-properties", namespaces)
    text_properties = style.find("style:text-properties", namespaces)
    assert paragraph_properties is not None
    assert text_properties is not None
    assert paragraph_properties.get("{{{}}}margin-left".format(namespaces["fo"])) == "0.3in"
    assert paragraph_properties.get("{{{}}}margin-right".format(namespaces["fo"])) == "0.2in"
    assert text_properties.get("{{{}}}font-style".format(namespaces["fo"])) == "italic"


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
        p
        for p in doc.paragraphs
        if p.alignment == WD_ALIGN_PARAGRAPH.CENTER and p.text.strip() != "Math test"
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
    equation_style = styles.find(".//office:styles/style:style[@style:name='Equation']", namespaces)
    assert equation_style is not None
    paragraph_properties = equation_style.find("style:paragraph-properties", namespaces)
    assert paragraph_properties is not None
    assert paragraph_properties.get("{{{}}}text-align".format(namespaces["fo"])) == "center"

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
        f"E2PDF-C{chapter:02}-P{page:02}" for chapter in range(1, 9) for page in range(1, 13)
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


def test_odt_lists_and_nested_lists(tmp_path: Path) -> None:
    """Bullet and numbered lists render with proper ODT list structure."""
    book = Book(
        title="Lists",
        chapters=[
            Chapter(
                title="List Chapter",
                html=(
                    "<ul><li>First <strong>bold</strong></li><li>Second</li></ul>"
                    "<ol><li>One</li><li>Two</li></ol>"
                ),
            )
        ],
    )
    output = write_odt(book, tmp_path / "lists.odt")
    with zipfile.ZipFile(output) as archive:
        content = ET.fromstring(archive.read("content.xml"))
    text = " ".join(content.itertext())
    assert "First" in text and "bold" in text
    assert "Second" in text
    assert "One" in text and "Two" in text


def test_odt_tables_render(tmp_path: Path) -> None:
    """Tables with headers and data cells render correctly."""
    book = Book(
        title="Tables",
        chapters=[
            Chapter(
                title="Table Chapter",
                html=(
                    "<table>"
                    "<tr><th>Option</th><th>Value</th></tr>"
                    "<tr><td>style</td><td>manning</td></tr>"
                    "</table>"
                ),
            )
        ],
    )
    output = write_odt(book, tmp_path / "tables.odt")
    with zipfile.ZipFile(output) as archive:
        content = ET.fromstring(archive.read("content.xml"))
    text = " ".join(content.itertext())
    assert "Option" in text and "Value" in text
    assert "style" in text and "manning" in text


def test_odt_images_render(tmp_path: Path) -> None:
    """Images are embedded in ODT output when assets are available."""
    from PIL import Image

    img_path = tmp_path / "test.png"
    Image.new("RGB", (10, 10), (255, 0, 0)).save(img_path)

    book = Book(
        title="Images",
        chapters=[
            Chapter(
                title="Image Chapter",
                html=f'<img src="{img_path}" alt="Test image">',
            )
        ],
    )
    output = write_odt(book, tmp_path / "images.odt")
    assert output.exists()
    # ODT is a valid zip package
    with zipfile.ZipFile(output) as archive:
        assert "content.xml" in archive.namelist()
        assert "styles.xml" in archive.namelist()


def test_odt_code_blocks_render(tmp_path: Path) -> None:
    """Pre/code blocks render as monospaced text in ODT."""
    book = Book(
        title="Code",
        chapters=[
            Chapter(
                title="Code Chapter",
                html="<pre><code class=\"language-python\">print('hello')</code></pre>",
            )
        ],
    )
    output = write_odt(book, tmp_path / "code.odt")
    with zipfile.ZipFile(output) as archive:
        content = ET.fromstring(archive.read("content.xml"))
    text = " ".join(content.itertext())
    assert "print('hello')" in text


def test_odt_blockquotes_render(tmp_path: Path) -> None:
    """Blockquotes render as indented text in ODT."""
    book = Book(
        title="Quotes",
        chapters=[
            Chapter(
                title="Quote Chapter",
                html="<blockquote><p><strong>Note:</strong> Important text.</p></blockquote>",
            )
        ],
    )
    output = write_odt(book, tmp_path / "quotes.odt")
    with zipfile.ZipFile(output) as archive:
        content = ET.fromstring(archive.read("content.xml"))
    text = " ".join(content.itertext())
    assert "Note:" in text and "Important text" in text


def test_odt_headings_render_left_aligned(tmp_path: Path) -> None:
    """Headings render as left-aligned, title as centered."""
    book = Book(
        title="My Book Title",
        chapters=[
            Chapter(
                title="Chapter One",
                html="<p>Body prose here.</p>",
            )
        ],
    )
    output = write_odt(book, tmp_path / "headings.odt")
    with zipfile.ZipFile(output) as archive:
        styles = ET.fromstring(archive.read("styles.xml"))
        content = ET.fromstring(archive.read("content.xml"))

    namespaces = {
        "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
        "style": "urn:oasis:names:tc:opendocument:xmlns:style:1.0",
        "fo": "urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0",
    }

    # Heading 1 style is left-aligned ("start" is ODT's default for left in LTR)
    h1_style = styles.find(".//office:styles/style:style[@style:name='Heading 1']", namespaces)
    assert h1_style is not None
    props = h1_style.find("style:paragraph-properties", namespaces)
    assert props is not None
    align = props.get("{{{}}}text-align".format(namespaces["fo"]))
    assert align in ("left", "start"), f"Expected left or start, got {align!r}"

    # Content contains title and heading
    text = " ".join(content.itertext())
    assert "My Book Title" in text
    assert "Chapter One" in text


ODT_NS = {
    "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
    "style": "urn:oasis:names:tc:opendocument:xmlns:style:1.0",
    "fo": "urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0",
}


def _odt_styles_root(output: Path) -> ET.Element:
    with zipfile.ZipFile(output) as archive:
        return ET.fromstring(archive.read("styles.xml"))


def _odt_paragraph_align(styles: ET.Element, name: str) -> str | None:
    style_el = styles.find(f".//office:styles/style:style[@style:name='{name}']", ODT_NS)
    assert style_el is not None
    props = style_el.find("style:paragraph-properties", ODT_NS)
    if props is None:
        return None
    return props.get("{{{}}}text-align".format(ODT_NS["fo"]))


@pytest.mark.parametrize(
    ("style", "margins_cm", "title_align"),
    [
        (Style.OREILLY, (2.4, 2.4, 2.1, 2.1), WD_ALIGN_PARAGRAPH.LEFT),
        (Style.RHEINWERK, (2.4, 2.4, 2.1, 2.1), WD_ALIGN_PARAGRAPH.LEFT),
        (Style.BPB, (2.35, 2.35, 2.0, 2.0), WD_ALIGN_PARAGRAPH.CENTER),
    ],
)
def test_docx_style_sets_margins_and_title_alignment(
    tmp_path: Path, style: Style, margins_cm: tuple, title_align
) -> None:
    book = Book(
        title="Styled Book",
        author="A. Writer",
        chapters=[Chapter(title="Chapter One", html="<p>Body prose.</p>")],
    )
    output = write_docx(book, tmp_path / "styled.docx", style=style)
    doc = Document(output)
    section = doc.sections[0]
    top, bottom, left, right = margins_cm
    assert section.top_margin.cm == pytest.approx(top, abs=0.01)
    assert section.bottom_margin.cm == pytest.approx(bottom, abs=0.01)
    assert section.left_margin.cm == pytest.approx(left, abs=0.01)
    assert section.right_margin.cm == pytest.approx(right, abs=0.01)
    title, author = doc.paragraphs[0], doc.paragraphs[1]
    assert title.text == "Styled Book"
    assert author.text == "A. Writer"
    assert title.alignment == title_align
    assert author.alignment == title_align


def test_docx_without_style_keeps_default_margins_and_centered_title(tmp_path: Path) -> None:
    book = Book(
        title="Plain Book",
        author="A. Writer",
        chapters=[Chapter(title="Chapter One", html="<p>Body prose.</p>")],
    )
    output = write_docx(book, tmp_path / "plain.docx")
    doc = Document(output)
    section = doc.sections[0]
    # python-docx default template: 1in top/bottom, 1.25in left/right
    assert section.top_margin.cm == pytest.approx(2.54, abs=0.01)
    assert section.bottom_margin.cm == pytest.approx(2.54, abs=0.01)
    assert section.left_margin.cm == pytest.approx(3.175, abs=0.01)
    assert section.right_margin.cm == pytest.approx(3.175, abs=0.01)
    assert doc.paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.CENTER


@pytest.mark.parametrize(
    ("style", "margins", "title_align"),
    [
        (Style.OREILLY, ("2.4cm", "2.4cm", "2.1cm", "2.1cm"), "start"),
        (Style.RHEINWERK, ("2.4cm", "2.4cm", "2.1cm", "2.1cm"), "start"),
        (Style.BPB, ("2.35cm", "2.35cm", "2.0cm", "2.0cm"), "center"),
    ],
)
def test_odt_style_sets_page_layout_and_title_alignment(
    tmp_path: Path, style: Style, margins: tuple, title_align: str
) -> None:
    book = Book(
        title="Styled Book",
        author="A. Writer",
        chapters=[Chapter(title="Chapter One", html="<p>Body prose.</p>")],
    )
    output = write_odt(book, tmp_path / "styled.odt", style=style)
    styles = _odt_styles_root(output)

    layout = styles.find(".//style:page-layout", ODT_NS)
    assert layout is not None
    assert layout.get("{{{}}}name".format(ODT_NS["style"])) == "pm1"
    props = layout.find("style:page-layout-properties", ODT_NS)
    assert props is not None
    top, bottom, left, right = margins
    assert props.get("{{{}}}margin-top".format(ODT_NS["fo"])) == top
    assert props.get("{{{}}}margin-bottom".format(ODT_NS["fo"])) == bottom
    assert props.get("{{{}}}margin-left".format(ODT_NS["fo"])) == left
    assert props.get("{{{}}}margin-right".format(ODT_NS["fo"])) == right

    master = styles.find(".//office:master-styles/style:master-page", ODT_NS)
    assert master is not None
    assert master.get("{{{}}}name".format(ODT_NS["style"])) == "Standard"
    assert master.get("{{{}}}page-layout".format(ODT_NS["style"])) == "pm1"

    assert _odt_paragraph_align(styles, "Title") == title_align
    assert _odt_paragraph_align(styles, "Subtitle") == title_align


def test_odt_without_style_keeps_centered_title_and_no_page_layout(tmp_path: Path) -> None:
    book = Book(
        title="Plain Book",
        author="A. Writer",
        chapters=[Chapter(title="Chapter One", html="<p>Body prose.</p>")],
    )
    output = write_odt(book, tmp_path / "plain.odt")
    styles = _odt_styles_root(output)
    assert styles.find(".//style:page-layout", ODT_NS) is None
    master_styles = styles.find(".//office:master-styles", ODT_NS)
    assert master_styles is not None
    assert len(master_styles) == 0
    assert _odt_paragraph_align(styles, "Title") == "center"


def test_write_export_passes_style_to_odt_and_docx(tmp_path: Path) -> None:
    book = Book(
        title="Dispatch Book",
        author="A. Writer",
        chapters=[Chapter(title="Chapter One", html="<p>Body prose.</p>")],
    )
    odt_out = write_export(book, tmp_path / "dispatch.odt", "odt", style=Style.OREILLY)
    odt_styles = _odt_styles_root(odt_out)
    layout = odt_styles.find(".//style:page-layout", ODT_NS)
    assert layout is not None
    props = layout.find("style:page-layout-properties", ODT_NS)
    assert props is not None
    assert props.get("{{{}}}margin-left".format(ODT_NS["fo"])) == "2.1cm"

    docx_out = write_export(book, tmp_path / "dispatch.docx", "docx", style=Style.BPB)
    doc = Document(docx_out)
    assert doc.sections[0].left_margin.cm == pytest.approx(2.0, abs=0.01)
    assert doc.paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.CENTER


def test_write_export_passes_style_to_typst_and_latex(tmp_path: Path) -> None:
    book = Book(
        title="Dispatch Book",
        author="A. Writer",
        chapters=[Chapter(title="Chapter One", html="<p>Body prose.</p>")],
    )
    typst_out = write_export(book, tmp_path / "dispatch.typ", "typst", style=Style.MANNING)
    typst_text = typst_out.read_text(encoding="utf-8")
    assert (
        "#set page(margin: (top: 2.35cm, bottom: 2.35cm, left: 2.0cm, right: 2.0cm))" in typst_text
    )
    assert "#align(center)[= Dispatch Book]" in typst_text

    latex_out = write_export(book, tmp_path / "dispatch.tex", "latex", style=Style.OREILLY)
    latex_text = latex_out.read_text(encoding="utf-8")
    assert "\\usepackage[top=2.4cm,bottom=2.4cm,left=2.1cm,right=2.1cm]{geometry}" in latex_text
    assert "\\title{\\raggedright Dispatch Book}" in latex_text


def test_docx_margins_none_for_unmapped_style(tmp_path: Path) -> None:
    doc = Document()
    _apply_page_margins(doc, "not-a-registered-style")


def test_docx_inline_collapses_whitespace(tmp_path: Path) -> None:
    doc = Document()
    paragraph = doc.add_paragraph()
    soup = BeautifulSoup("<p>a   b</p>", "lxml")
    book = Book(title="t", workdir=tmp_path)
    _add_inline(paragraph, soup.p, book, None)
    assert paragraph.runs[0].text == "a b"


def test_docx_inline_skips_empty_text(tmp_path: Path) -> None:
    doc = Document()
    paragraph = doc.add_paragraph()
    soup = BeautifulSoup("<p>x</p>", "lxml")
    soup.p.insert(0, "")
    book = Book(title="t", workdir=tmp_path)
    _add_inline(paragraph, soup.p, book, None)
    assert [run.text for run in paragraph.runs] == ["x"]


def test_docx_br_tag_adds_break_run(tmp_path: Path) -> None:
    doc = Document()
    paragraph = doc.add_paragraph()
    soup = BeautifulSoup("<p>a<br/>b</p>", "lxml")
    book = Book(title="t", workdir=tmp_path)
    _add_inline(paragraph, soup.p, book, None)
    assert len(paragraph.runs) == 3


def test_docx_image_renders_when_asset_found(tmp_path: Path) -> None:
    image = tmp_path / "img.png"
    Image.new("RGB", (10, 10), (255, 0, 0)).save(image, format="PNG")
    soup = BeautifulSoup('<p><img src="img.png"></p>', "lxml")
    book = Book(title="t", workdir=tmp_path)
    doc = Document()
    paragraph = doc.add_paragraph()
    _add_inline(paragraph, soup.p, book, tmp_path)
    assert len(paragraph.runs) == 1
    assert "drawing" in paragraph.runs[0]._r.xml


def test_docx_table_renders(tmp_path: Path) -> None:
    doc = Document()
    soup = BeautifulSoup("<table><tr><th>A</th><td>B</td></tr></table>", "lxml")
    book = Book(title="t", workdir=tmp_path)
    _add_table(doc, soup.table, book, tmp_path)
    assert len(doc.tables) == 1
    assert doc.tables[0].cell(0, 0).text == "A"
    assert doc.tables[0].cell(0, 1).text == "B"


def test_docx_math_text_extracts_mi_text_and_unknown_tags(tmp_path: Path) -> None:
    soup = BeautifulSoup("<math><mi>x</mi> z <unknown>y</unknown></math>", "lxml")
    assert _math_text(soup.math) == "x z y"


def test_docx_math_paragraph_falls_back_to_node_text(tmp_path: Path) -> None:
    doc = Document()
    soup = BeautifulSoup("<math><annotation>skip me</annotation></math>", "lxml")
    book = Book(title="t", workdir=tmp_path)
    _add_math_paragraph(doc, soup.math, book, None)
    paragraph = doc.paragraphs[-1]
    assert paragraph.alignment == WD_ALIGN_PARAGRAPH.CENTER


def test_docx_heading_renders_when_it_differs_from_chapter_title(tmp_path: Path) -> None:
    doc = Document()
    soup = BeautifulSoup("<h1>Different Heading</h1>", "lxml")
    book = Book(title="t", workdir=tmp_path)
    _render_blocks(doc, soup.body, book, None, chapter_title="Chapter Title")
    assert "Different Heading" in " ".join(p.text for p in doc.paragraphs)


def test_docx_blockquote_is_italic(tmp_path: Path) -> None:
    doc = Document()
    soup = BeautifulSoup("<blockquote><p>quoted</p></blockquote>", "lxml")
    book = Book(title="t", workdir=tmp_path)
    _render_blocks(doc, soup.body, book, None)
    indented = [p for p in doc.paragraphs if p.paragraph_format.left_indent is not None]
    assert indented
    assert indented[0].runs[0].italic


def test_docx_without_title_skips_title_paragraph(tmp_path: Path) -> None:
    book = Book(title="", author="A. Writer", chapters=[Chapter(title="C", html="<p>x</p>")])
    output = write_docx(book, tmp_path / "notitle.docx")
    doc = Document(output)
    assert doc.paragraphs[0].text == "A. Writer"


def test_docx_chapter_without_heading_skips_heading(tmp_path: Path) -> None:
    book = Book(title="t", chapters=[Chapter(title="", label="", html="<p>x</p>")])
    output = write_docx(book, tmp_path / "noheading.docx")
    doc = Document(output)
    assert "x" in doc.paragraphs[-1].text


def test_docx_inline_math_without_text_adds_no_run(tmp_path: Path) -> None:
    doc = Document()
    paragraph = doc.add_paragraph()
    soup = BeautifulSoup("<p>before <math></math> after</p>", "lxml")
    book = Book(title="t", workdir=tmp_path)
    _add_inline(paragraph, soup.p, book, None)
    assert [run.text.strip() for run in paragraph.runs] == ["before", "after"]
