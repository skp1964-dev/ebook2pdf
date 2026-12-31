from pathlib import Path

import pytest

from ebook2pdf.config import Style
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

    def fake_render(book, output, options, *, progress=None):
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


def test_equations_center_and_numbers_right(tmp_path: Path) -> None:
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (600, 180), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((10, 10, 590, 170), outline="black", width=3)
    image.save(tmp_path / "equation.png")
    source = tmp_path / "html"
    source.mkdir()
    (source / "equation.png").write_bytes((tmp_path / "equation.png").read_bytes())
    (source / "index.html").write_text(
        """<html><body>
        <h1>Equations</h1>
        <figure class="equation"><figcaption>
          <p class="mathImage"><img alt="eq1" src="equation.png"/></p>
          <p class="mathLabel">(0.1)</p>
        </figcaption></figure>
        <figure><figcaption>
          <p><img alt="eq2" src="equation.png"/></p>
          <p>(A.1)</p>
        </figcaption></figure>
        <div class="informalEquation">
          <span class="equationNumber">(2.1)</span>
          <img alt="eq5" src="equation.png"/>
        </div>
        <ul class="bullet-list"><li>A listed property:
          <figure class="formula"><figcaption>
            <p><img alt="eq3" src="equation.png"/></p>
            <p>[B-2]</p>
          </figcaption></figure>
          which completes the property.</li>
          <li>A nested property:
            <ul><li>
              <figure class="BS_math"><figcaption>
                <p class="BS_mathImage"><img alt="eq4" src="equation.png"/></p>
                <p class="BS_mathLabel">(0.2)</p>
              </figcaption></figure>
            </li></ul>
          </li></ul>
        </body></html>""",
        encoding="utf-8",
    )
    pdf = tmp_path / "equations.pdf"
    result = convert(source, pdf, ConvertOptions(force=True, verify=True))
    verification = result.render.verification
    assert verification is not None
    assert verification.ok
    assert len(verification.equation_labels) >= 5
    assert verification.equation_issues == []

    import pymupdf

    doc = pymupdf.open(pdf)
    labels = []
    centres = []
    for page in doc:
        right = page.rect.width - 2.0 * 72.0 / 2.54
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                text = "".join(span["text"] for span in line["spans"]).strip()
                if text in {"(0.1)", "(0.2)", "(A.1)", "[B-2]", "(2.1)"}:
                    labels.append((text, line["bbox"][2], right))
        for image_info in page.get_image_info():
            x0, _y0, x1, _y1 = image_info["bbox"]
            if x1 - x0 > 50:
                centres.append(((x0 + x1) / 2, page.rect.width / 2))
    assert len(labels) >= 5
    for _text, x1, right in labels:
        assert x1 >= right - 8
    assert centres
    for centre, page_centre in centres:
        assert abs(centre - page_centre) < 3


def test_agent_equation_retry_uses_math_guard(
    monkeypatch, markdown_book: Path, tmp_path: Path
) -> None:
    from ebook2pdf import pipeline
    from ebook2pdf.agent import AgentReviewResult, LayoutReviewResult
    from ebook2pdf.render import RenderResult
    from ebook2pdf.verify import Margins, VerifyResult

    calls = []

    def fake_render(book, output, options, *, progress=None):
        calls.append(options)
        issues = [(3, "number", 80.8, "(0.1)")] if len(calls) == 1 else []
        verification = VerifyResult(
            pdf=Path(output),
            pages=1,
            margins=Margins(),
            equation_labels=[(3, 80.8, "(0.1)")],
            equation_issues=issues,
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
        lambda self, verification, **kwargs: LayoutReviewResult(actions=["align_equations"]),
    )

    result = pipeline.convert(
        markdown_book,
        tmp_path / "book.pdf",
        pipeline.ConvertOptions(agent=True, force=True),
    )
    assert len(calls) == 2
    assert calls[0].math_guard is False
    assert calls[1].math_guard is True
    assert calls[1].media_guard is False
    assert any("align_equations" in warning for warning in result.warnings)


def test_code_paragraph_runs_become_one_block(tmp_path: Path) -> None:
    source = tmp_path / "html"
    source.mkdir()
    (source / "index.html").write_text(
        """<html><body>
        <h1>Code</h1>
        <p>Prose before the listing.</p>
        <p>Exploratory (inference) Attacks: this remains prose.</p>
        <p class="Code-Block"><span>import os</span></p>
        <p class="Code-Block"><span>VALUE = 1</span></p>
        <p class="Code-Block"><span>def main():</span></p>
        <p class="Code-Block"><span>    return VALUE</span></p>
        <p class="Code-Block"><span>raise RuntimeError("failed")</span></p>
        <p>Prose after the listing.</p>
        </body></html>""",
        encoding="utf-8",
    )
    pdf = tmp_path / "code.pdf"
    result = convert(source, pdf, ConvertOptions(force=True, verify=True))
    assert len(result.render.code_blocks) == 1
    code = result.render.code_blocks[0].text
    assert "VALUE = 1" in code
    assert "raise RuntimeError" in code
    assert "Prose after the listing." not in code
    assert "Exploratory (inference) Attacks" not in code
    assert "Prose after the listing." in result.book.plain_text()


def test_epub_with_missing_manifest_file_is_sanitized(normal_epub: Path, tmp_path: Path) -> None:
    import zipfile

    broken = tmp_path / "missing-js.epub"
    with zipfile.ZipFile(normal_epub) as source, zipfile.ZipFile(broken, "w") as target:
        for info in source.infolist():
            data = source.read(info.filename)
            if info.filename.endswith(".opf"):
                text = data.decode("utf-8")
                text = text.replace(
                    "</manifest>",
                    '<item id="missing-js" href="js/missing.js" '
                    'media-type="application/javascript"/></manifest>',
                )
                data = text.encode("utf-8")
            target.writestr(info, data)
    pdf = tmp_path / "missing-js.pdf"
    result = convert(broken, pdf, ConvertOptions(force=True, verify=True))
    assert result.render.pages >= 2
    assert any("sanitized" in warning for warning in result.warnings)


def test_nbsp_code_line_wraps_inside_margins(tmp_path: Path) -> None:
    source = tmp_path / "html"
    source.mkdir()
    line = "\u00a0".join(["CREATE INDEX idx_order_status ON orders"] * 4)
    (source / "index.html").write_text(
        f"<html><body><h1>SQL</h1><p>{line}</p></body></html>",
        encoding="utf-8",
    )
    pdf = tmp_path / "nbsp.pdf"
    result = convert(source, pdf, ConvertOptions(force=True, verify=True))
    verification = result.render.verification
    assert verification is not None
    assert verification.ok
    assert verification.beyond_right == []


def test_block_math_wraps_inside_margins(tmp_path: Path) -> None:
    source = tmp_path / "html"
    source.mkdir()
    long_formula = "".join(f"∂fi∂xj{i}" for i in range(40))
    (source / "index.html").write_text(
        "<html><body><h1>Math</h1><p><math display='block'>"
        f"<mtext>{long_formula}</mtext></math></p></body></html>",
        encoding="utf-8",
    )
    pdf = tmp_path / "mathml.pdf"
    result = convert(source, pdf, ConvertOptions(force=True, verify=True))
    verification = result.render.verification
    assert verification is not None
    assert verification.ok
    assert verification.beyond_right == []


def test_flattened_c_code_becomes_a_code_block(tmp_path: Path) -> None:
    source = tmp_path / "html"
    source.mkdir()
    (source / "index.html").write_text(
        """<html><body><h1>Code</h1>
        <p>#include &lt;stdio.h&gt; int main() { printf("hi"); return 0; }</p>
        <p>Prose after.</p></body></html>""",
        encoding="utf-8",
    )
    pdf = tmp_path / "flattened.pdf"
    result = convert(source, pdf, ConvertOptions(force=True, verify=True))
    assert len(result.render.code_blocks) == 1
    code = result.render.code_blocks[0].text
    assert "#include <stdio.h>" in code
    assert "int main()" in code
    assert "Prose after." not in code


@pytest.mark.parametrize("style", list(Style))
def test_book_styles_render(style: Style, markdown_book: Path, tmp_path: Path) -> None:
    pdf = tmp_path / f"{style.value}.pdf"
    result = convert(
        markdown_book,
        pdf,
        ConvertOptions(style=style, force=True, verify=True),
    )
    assert pdf.exists()
    assert result.render.pages >= 3
    assert result.render.verification is not None
    assert result.render.verification.ok


def test_pipeline_auto_detects_style(normal_epub: Path, tmp_path: Path) -> None:
    import zipfile

    packt = tmp_path / "packt.epub"
    with zipfile.ZipFile(normal_epub) as source, zipfile.ZipFile(packt, "w") as target:
        for info in source.infolist():
            data = source.read(info.filename)
            if info.filename.endswith(".opf"):
                text = data.decode("utf-8")
                text = text.replace(
                    "</metadata>",
                    "<dc:publisher>Packt Publishing</dc:publisher></metadata>",
                )
                data = text.encode("utf-8")
            target.writestr(info, data)

    inferred = convert(packt, tmp_path / "inferred.pdf", ConvertOptions(force=True, verify=True))
    assert inferred.style is Style.PACKT
    assert inferred.style_auto is True

    explicit = convert(
        packt,
        tmp_path / "explicit.pdf",
        ConvertOptions(style=Style.OREILLY, force=True, verify=True),
    )
    assert explicit.style is Style.OREILLY
    assert explicit.style_auto is False


def test_nested_epub_heading_and_toc_roles() -> None:
    from bs4 import BeautifulSoup

    from ebook2pdf.ingest.html import chapters_from_soup, document_role
    from ebook2pdf.model import Book, Chapter
    from ebook2pdf.render.html import _toc

    chapter_html = """<html><body>
    <section epub:type="chapter"><header>
      <h1 class="chaplabel">
        <span class="chapnum"><span>C</span><span class="chsmall">HAPTER</span><span> 3</span></span>
        <span class="chaptitle"><span>Move</span><span>ment Classification</span></span>
      </h1>
    </header><p>Chapter body.</p><h2>Introduction</h2></section>
    </body></html>"""
    chapter_soup = BeautifulSoup(chapter_html, "lxml")
    chapters = chapters_from_soup(
        chapter_soup,
        "Section 2",
        "ch03.xhtml",
        role=document_role(chapter_soup),
        allow_untitled=False,
    )
    assert len(chapters) == 1
    assert chapters[0].label == "Chapter 3"
    assert chapters[0].title == "Movement Classification"
    assert chapters[0].include_in_toc is True

    toc_soup = BeautifulSoup(
        '<html><body><section epub:type="toc"><h1>Table of Contents</h1>'
        "<p>Contents body.</p></section></body></html>",
        "lxml",
    )
    assert (
        chapters_from_soup(
            toc_soup,
            "Section 1",
            "contents.xhtml",
            role=document_role(toc_soup),
            allow_untitled=False,
        )
        == []
    )

    index_soup = BeautifulSoup(
        '<html><body><section epub:type="index"><h1>Index</h1><p>A</p></section></body></html>',
        "lxml",
    )
    index_chapters = chapters_from_soup(
        index_soup,
        "Section 18",
        "index.xhtml",
        role=document_role(index_soup),
        allow_untitled=False,
    )
    assert len(index_chapters) == 1
    assert index_chapters[0].include_in_toc is False

    book = Book(
        title="Test",
        chapters=[
            Chapter(title="Front Matter", html=""),
            Chapter(title="Body", label="Chapter 1", html=""),
        ],
    )
    book.chapters[0].include_in_toc = False
    toc = _toc(book)
    assert "Front Matter" not in toc
    assert "Chapter 1 · Body" in toc


def test_empty_heading_recovers_title_from_blocks() -> None:
    from bs4 import BeautifulSoup

    from ebook2pdf.ingest.html import chapters_from_soup

    soup = BeautifulSoup(
        """<html><body><div>
        <h1></h1>
        <p>Chapter 7</p>
        <p>Advanced Routing</p>
        <p>Body text.</p>
        </div></body></html>""",
        "lxml",
    )
    chapters = chapters_from_soup(
        soup,
        "Section 2",
        "chapter.xhtml",
        allow_untitled=True,
        use_fallback_title=False,
    )
    assert len(chapters) == 1
    assert chapters[0].label == "Chapter 7"
    assert chapters[0].title == "Advanced Routing"
    assert chapters[0].include_in_toc is True


def test_source_contents_document_is_skipped() -> None:
    from bs4 import BeautifulSoup

    from ebook2pdf.ingest.html import chapters_from_soup

    soup = BeautifulSoup(
        "<html><body><section><h1>Table of Contents</h1>"
        "<p>1. Introduction</p></section></body></html>",
        "lxml",
    )
    assert (
        chapters_from_soup(
            soup,
            "Section 1",
            "contents.xhtml",
            allow_untitled=True,
            use_fallback_title=False,
        )
        == []
    )


def test_manning_chapter_number_and_title_classes() -> None:
    from bs4 import BeautifulSoup

    from ebook2pdf.ingest.html import chapters_from_soup

    soup = BeautifulSoup(
        """<html><body>
        <h1 class="readable-text-h1">
          <span class="chapter-title-numbering"><span class="num-string">7</span></span>
          <span class="chapter-title-text">Building robust agents with evaluation</span>
        </h1>
        <p>Body text.</p></body></html>""",
        "lxml",
    )
    chapters = chapters_from_soup(soup, "Section 1", "chapter-7.html", allow_untitled=True)
    assert len(chapters) == 1
    assert chapters[0].label == "Chapter 7"
    assert chapters[0].title == "Building robust agents with evaluation"
    assert chapters[0].include_in_toc is True


def test_manning_appendix_merged_title_keeps_heading_text() -> None:
    from bs4 import BeautifulSoup

    from ebook2pdf.ingest.html import chapters_from_soup

    soup = BeautifulSoup(
        """<html><body><h1 class="readable-text-h1">
        <span class="chapter-title-merged">appendix B</span>
        Node.js setup for local MCP servers</h1>
        <p>Body text.</p></body></html>""",
        "lxml",
    )
    chapters = chapters_from_soup(soup, "Section 1", "appendix-b.html")
    assert len(chapters) == 1
    assert chapters[0].label == "Appendix B"
    assert chapters[0].title == "Node.js setup for local MCP servers"


def test_toc_page_numbers_flush_right_and_real(tmp_path: Path) -> None:
    """Regression test for WeasyPrint ``target-counter`` ToC page numbers.

    The ToC page numbers must be real (not all 0), flush right, and not
    stacked on top of each other (y advancing by only a few points per line).
    Chapter titles are word-based so the only digits on a ToC page are the
    page numbers themselves, which keeps the verify_pdf all-zero check
    meaningful.
    """
    import pymupdf

    from ebook2pdf.config import Style
    from ebook2pdf.model import Book, Chapter
    from ebook2pdf.render.html import RenderOptions, render_book
    from ebook2pdf.verify import verify_pdf

    titles = [
        "Introduction",
        "Getting Started",
        "Core Concepts",
        "Syntax and Types",
        "Ownership and Borrowing",
        "Lifetimes",
        "Structs and Enums",
        "Traits",
        "Generics",
        "Collections",
        "Error Handling",
        "Testing",
        "Concurrency",
        "Unsafe Rust",
        "Macros",
        "The Standard Library",
    ]
    chapters = []
    for title in titles:
        body = (
            "<h2>Overview</h2>"
            "<p>Body paragraph one with prose to give the chapter height.</p>"
            "<p>Body paragraph two continues on its own page.</p>"
        )
        chapters.append(Chapter(title=title, label="", html=body, include_in_toc=True))
    book = Book(
        title="ToC Regression Book",
        author="QA",
        chapters=chapters,
        workdir=tmp_path / "work",
    )
    pdf = tmp_path / "toc.pdf"
    result = render_book(book, pdf, RenderOptions(style=Style.MANNING, verify=False, no_cover=True))
    assert pdf.exists()
    assert result.toc_entries == 2 * len(chapters)

    # Hook into the existing verify_pdf all-zero ToC warning path.
    verification = verify_pdf(pdf)
    assert verification.toc_pages, "no ToC page detected by verify_pdf"
    assert not any("page numbers are all 0" in w for w in verification.warnings), (
        verification.warnings
    )

    # Geometry: page numbers flush right and not stacked.
    doc = pymupdf.open(pdf)
    try:
        width = doc[0].rect.width
        right_edge = width - 2.0 * 72.0 / 2.54  # manning right margin = 2 cm
        found = False
        for pno in verification.toc_pages:
            page = doc[pno - 1]
            words = page.get_text("words")
            nums = [w for w in words if w[4].isdigit() and w[2] > right_edge - 70]
            nums.sort(key=lambda w: (w[1], w[0]))
            assert nums, f"no right-aligned page numbers on ToC page {pno}"
            found = True
            ys = [w[1] for w in nums]
            for earlier, later in zip(ys, ys[1:], strict=False):
                assert later - earlier > 4, (
                    f"stacked ToC page numbers y {earlier:.1f} -> {later:.1f}"
                )
            for w in nums:
                assert w[2] > right_edge - 30, f"ToC page number not flush right: x1={w[2]:.1f}"
        assert found, "no Contents page rendered"
    finally:
        doc.close()
