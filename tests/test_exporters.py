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
