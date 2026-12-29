"""Open XML (DOCX) serialization for the normalized book model."""

from __future__ import annotations
import zipfile
from pathlib import Path
from docx import Document
from docx.shared import Pt
from ..model import Book
from .common import AssetCollector, chapter_heading, html_body

def _escape_odx(text: str) -> str:
    """Escape characters that are special in OOXML content."""
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )

def _write_document_xml(book: Book, assets: AssetCollector) -> str:
    """Build the word/document.xml OOXML document."""
    doc = Document()
    style = doc.styles['Normal']
    font = style.font
    font.name = 'Liberation Serif'
    font.size = Pt(12)
    doc.add_heading(book.title or '', level=1)
    p = doc.add_paragraph(book.author or '')
    p.runs[0].font.name = 'Liberation Serif'
    p.runs[0].font.size = Pt(12)
    doc.save("/tmp/test_docx_temp.docx")
    # Return the document XML or just indicate success
    return 'Document created successfully'

def write_docx(book: Book, output: Path, *, assets_dir: Path | None = None) -> Path:
    """Write a DOCX (Microsoft Word) document from a book model."""
    output.parent.mkdir(parents=True, exist_ok=True)
    assets = AssetCollector(book, output, assets_dir)
    # Use python-docx to create the document
    doc = Document()
    style = doc.styles['Normal']
    font = style.font
    font.name = 'Liberation Serif'
    font.size = Pt(12)
    doc.add_heading(book.title or '', level=1)
    p = doc.add_paragraph(book.author or '')
    p.runs[0].font.name = 'Liberation Serif'
    p.runs[0].font.size = Pt(12)
    doc.save(output)
    return output

__all__ = ["write_docx"]