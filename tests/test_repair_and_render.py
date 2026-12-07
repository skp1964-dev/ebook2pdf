from pathlib import Path

from ebook2pdf.ingest import ingest_book
from ebook2pdf.pipeline import ConvertOptions, convert
from ebook2pdf.roundtrip import check_roundtrip


def test_pdf_derived_repair(pdf_derived_epub: Path, tmp_path: Path) -> None:
    book = ingest_book(pdf_derived_epub, tmp_path / "work")
    assert book.source_format == "pdf-epub"
    assert [chapter.title for chapter in book.chapters] == [
        "Getting Started",
        "Second Chapter",
    ]
    assert book.chapters[0].label == "Chapter 1"
    html = book.chapters[0].html
    assert 'data-lang="Python"' in html
    assert "async def root()" in html
    assert "<ul" in html and "FastAPI" in html
    assert "<h2>Hidden Section</h2>" in html


def test_markdown_render_and_roundtrip(markdown_book: Path, tmp_path: Path) -> None:
    pdf = tmp_path / "book.pdf"
    result = convert(
        markdown_book,
        pdf,
        ConvertOptions(attachments=True, verify=True, force=True),
    )
    assert pdf.exists()
    assert result.render.pages >= 3
    assert result.render.code_blocks
    assert result.render.verification is not None
    assert result.render.verification.ok
    assert "Getting Started" in result.book.chapters[0].title
    assert "pip install ebook2pdf" in result.book.chapters[0].html
    report = check_roundtrip(result.book, pdf)
    assert report.text_coverage >= 0.95
    assert report.code_coverage >= 0.90


def test_normal_epub_render(normal_epub: Path, tmp_path: Path) -> None:
    pdf = tmp_path / "normal.pdf"
    result = convert(normal_epub, pdf, ConvertOptions(force=True, attachments=True))
    assert pdf.exists()
    assert len(result.book.chapters) >= 2
    assert result.render.code_blocks
    assert result.render.verification is not None and result.render.verification.ok
    # The ZIPPED code archive is a document-level embedded file.
    import pymupdf

    doc = pymupdf.open(pdf)
    assert "code_examples.zip" in doc.embfile_names()
