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
