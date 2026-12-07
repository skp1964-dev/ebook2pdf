import pytest

from ebook2pdf.gui import launch_gui


def test_invalid_backend() -> None:
    with pytest.raises(ValueError):
        launch_gui("bogus")
