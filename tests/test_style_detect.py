from pathlib import Path

import pytest

from ebook2pdf.config import Style
from ebook2pdf.model import Book
from ebook2pdf.style_detect import detect_style


@pytest.mark.parametrize(
    ("publisher", "expected"),
    [
        ("Manning Publications Co.", Style.MANNING),
        ("O'Reilly Media, Inc.", Style.OREILLY),
        ("Packt Publishing", Style.PACKT),
        ("BPB Online", Style.BPB),
        ("Rheinwerk Publishing", Style.RHEINWERK),
        ("CRC Press", None),
        ("", None),
    ],
)
def test_detect_style_from_publisher(publisher: str, expected: Style | None) -> None:
    assert detect_style(Book(title="A Book", publisher=publisher)) is expected


def test_detect_style_from_title_or_path() -> None:
    assert detect_style(Book(title="A Packt Handbook")) is Style.PACKT
    assert (
        detect_style(Book(title="Untitled", source_path=Path("/books/BPB-Guide.epub"))) is Style.BPB
    )
    assert detect_style(Book(title="Rheinwerk Computing Guide")) is Style.RHEINWERK


def test_detect_style_prefers_publisher_over_title() -> None:
    book = Book(title="A Packt Handbook", publisher="Manning Publications Co.")
    assert detect_style(book) is Style.MANNING
