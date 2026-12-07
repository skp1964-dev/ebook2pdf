from pathlib import Path

from ebook2pdf.pipeline import ConvertOptions, convert
from ebook2pdf.roundtrip import check_roundtrip


def test_roundtrip_markdown(markdown_book: Path, tmp_path: Path) -> None:
    pdf = tmp_path / "roundtrip.pdf"
    result = convert(markdown_book, pdf, ConvertOptions(force=True))
    report = check_roundtrip(result.book, pdf)
    assert report.text_coverage >= 0.95
    assert report.code_coverage >= 0.90
    assert report.code_blocks >= 1
