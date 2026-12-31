"""Tests for the Qt GUI launcher (gui.py)."""

from __future__ import annotations

import sys

import pytest

from ebook2pdf.gui import launch_gui


def test_launch_gui_raises_when_pyside_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """launch_gui raises RuntimeError when ebook2pdf.qt_gui cannot be imported."""
    monkeypatch.delitem(sys.modules, "ebook2pdf.qt_gui", raising=False)
    monkeypatch.setitem(sys.modules, "ebook2pdf.qt_gui", None)

    with pytest.raises(RuntimeError, match="PySide6 is not installed"):
        launch_gui()


def test_launch_gui_error_message(monkeypatch: pytest.MonkeyPatch) -> None:
    """Error message mentions the GUI extra installation path."""
    monkeypatch.delitem(sys.modules, "ebook2pdf.qt_gui", raising=False)
    monkeypatch.setitem(sys.modules, "ebook2pdf.qt_gui", None)

    try:
        launch_gui()
    except RuntimeError as exc:
        assert "uv sync --extra gui" in str(exc)
        assert "python3-pyside6.qtwidgets" in str(exc)
    else:
        pytest.fail("expected RuntimeError")
