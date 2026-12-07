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


def test_large_figure_scales_and_centres(tmp_path: Path) -> None:
    from PIL import Image

    source = tmp_path / "html"
    source.mkdir()
    Image.new("RGB", (1600, 600), (40, 90, 140)).save(source / "wide.png")
    Image.new("RGB", (400, 200), (90, 140, 40)).save(source / "small.png")
    (source / "index.html").write_text(
        """<html><body>
        <h1>Figures</h1>
        <p>A deliberately oversized figure follows.</p>
        <figure><img src="wide.png" alt="wide figure"/></figure>
        <p>A smaller figure follows.</p>
        <figure><img src="small.png" alt="small figure"/></figure>
        <p>Both figures must stay inside the text box and be centred.</p>
        </body></html>""",
        encoding="utf-8",
    )
    pdf = tmp_path / "figures.pdf"
    result = convert(source, pdf, ConvertOptions(force=True, verify=True))
    assert result.render.verification is not None
    assert result.render.verification.ok
    assert result.render.verification.media_out == []

    import pymupdf

    doc = pymupdf.open(pdf)
    images = [
        (page.rect, image["bbox"])
        for page in doc
        for image in page.get_image_info()
        if image["bbox"][2] - image["bbox"][0] > 100
    ]
    assert len(images) >= 2, "both figures should be drawn"
    for page_rect, (x0, _y0, x1, _y1) in images:
        assert x1 - x0 <= page_rect.width - 2 * 2.0 * 72.0 / 2.54 + 1
        assert abs((x0 + x1) / 2 - page_rect.width / 2) < 2


def test_agent_layout_retry_uses_media_guard(
    monkeypatch, markdown_book: Path, tmp_path: Path
) -> None:
    from ebook2pdf import pipeline
    from ebook2pdf.agent import AgentReviewResult, LayoutReviewResult
    from ebook2pdf.render import RenderResult
    from ebook2pdf.verify import Margins, VerifyResult

    calls = []

    def fake_render(book, output, options):
        calls.append(options)
        media_out = [(8, "image", (90.7, 400.0, 630.7, 600.0))] if len(calls) == 1 else []
        verification = VerifyResult(
            pdf=Path(output),
            pages=1,
            margins=Margins(),
            media_out=media_out,
            images_outside=len(media_out),
        )
        return RenderResult(
            pdf=Path(output),
            pages=1,
            toc_entries=0,
            verification=verification,
        )

    monkeypatch.setattr(pipeline, "render_book", fake_render)
    monkeypatch.setattr(
        "ebook2pdf.agent.AgentReviewer.review",
        lambda self, book, **kwargs: AgentReviewResult(),
    )
    monkeypatch.setattr(
        "ebook2pdf.agent.AgentReviewer.review_layout",
        lambda self, verification, **kwargs: LayoutReviewResult(actions=["fit_media"]),
    )

    result = pipeline.convert(
        markdown_book,
        tmp_path / "book.pdf",
        pipeline.ConvertOptions(agent=True, force=True),
    )
    assert len(calls) == 2
    assert calls[0].media_guard is False
    assert calls[1].media_guard is True
    assert any("layout fix" in warning for warning in result.warnings)
