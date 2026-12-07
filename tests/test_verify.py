from pathlib import Path

from ebook2pdf.verify import Margins, verify_pdf


def test_verify_ok_and_bad_margins(markdown_book: Path, tmp_path: Path) -> None:
    from ebook2pdf.pipeline import ConvertOptions, convert

    pdf = tmp_path / "verify.pdf"
    result = convert(markdown_book, pdf, ConvertOptions(force=True, verify=False))
    assert result.render.pages > 0
    good = verify_pdf(pdf, margins=Margins())
    assert good.ok
    # A deliberately huge left margin makes the body text appear outside.
    bad = verify_pdf(pdf, margins=Margins(left_cm=8.0))
    assert not bad.ok
    assert bad.beyond_left


def test_verify_detects_left_aligned_equation(tmp_path: Path) -> None:
    from PIL import Image
    from weasyprint import HTML

    Image.new("RGB", (300, 100), "white").save(tmp_path / "equation.png")
    pdf = tmp_path / "left-equation.pdf"
    HTML(
        string="""<html><head><style>
        @page { size: A4; margin: 2.35cm 2cm; }
        body { font-size: 10pt; }
        figure { text-align: left; margin: 0; }
        figcaption { margin: 0; }
        </style></head><body>
        <p>Before.</p>
        <figure><img src="equation.png"/><figcaption><p>(0.1)</p></figcaption></figure>
        <p>After.</p>
        </body></html>""",
        base_url=str(tmp_path) + "/",
    ).write_pdf(pdf)
    result = verify_pdf(pdf, margins=Margins())
    assert result.equation_labels
    assert result.equation_issues
    assert not result.ok


def test_pdf_derived_report_ignores_normal_code_book() -> None:
    from bs4 import BeautifulSoup

    from ebook2pdf.ingest.epub import pdf_derived_report

    normal = BeautifulSoup(
        "<html><body><h1>Chapter</h1><h1>Section</h1><pre>code</pre></body></html>",
        "lxml",
    )
    assert pdf_derived_report([("chapter.xhtml", normal)])["pdf_derived"] is False
    derived = BeautifulSoup(
        "<html><body><h1>Chapter</h1><h1>Section</h1>"
        + "".join(f'<p class="class_s9X">line {i}</p>' for i in range(6))
        + "</body></html>",
        "lxml",
    )
    assert pdf_derived_report([("chapter.xhtml", derived)])["pdf_derived"] is True


def test_pdf_derived_report_bullet_and_heading_guards() -> None:
    from bs4 import BeautifulSoup

    from ebook2pdf.ingest.epub import pdf_derived_report

    publisher_bullets = BeautifulSoup(
        "<html><body>" + "".join("<p>• item</p>" for _ in range(80)) + "<p>Text</p></body></html>",
        "lxml",
    )
    assert pdf_derived_report([("chapter.xhtml", publisher_bullets)])["pdf_derived"] is False
    extractor_bullets = BeautifulSoup(
        "<html><body>" + "".join("<p>● item</p>" for _ in range(80)) + "</body></html>",
        "lxml",
    )
    assert pdf_derived_report([("chapter.xhtml", extractor_bullets)])["pdf_derived"] is True
    normal_headings = BeautifulSoup(
        "<html><body><h1>Part</h1><h1>Chapter</h1><h2>Section</h2></body></html>",
        "lxml",
    )
    assert pdf_derived_report([("chapter.xhtml", normal_headings)])["pdf_derived"] is False
