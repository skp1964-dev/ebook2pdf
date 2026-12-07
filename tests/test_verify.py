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
