import os
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QListWidgetItem  # noqa: E402


def test_qt_batch_conversion(markdown_book: Path, tmp_path: Path) -> None:
    from ebook2pdf.qt_gui import Ebook2PDFWindow

    app = QApplication.instance() or QApplication([])
    window = Ebook2PDFWindow(show_dialogs=False)
    window.input_list.addItem(QListWidgetItem(str(markdown_book)))
    second = tmp_path / "second.md"
    second.write_text(markdown_book.read_text(encoding="utf-8"), encoding="utf-8")
    window.input_list.addItem(QListWidgetItem(str(second)))
    output_dir = tmp_path / "out"
    window.output_dir.setText(str(output_dir))
    window.start()
    worker = window.worker
    assert worker is not None
    deadline = time.monotonic() + 60
    while worker.isRunning() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()
    assert (output_dir / "notes.pdf").exists()
    assert (output_dir / "second.pdf").exists()
    window.close()


def test_qt_agent_prompt_enables_agent(monkeypatch, tmp_path: Path) -> None:
    from ebook2pdf import qt_gui
    from ebook2pdf.pipeline import BatchResult
    from ebook2pdf.qt_gui import Ebook2PDFWindow

    captured = {}

    def fake_convert_many(sources, options, **kwargs):
        captured["sources"] = sources
        captured["options"] = options
        return BatchResult(items=[])

    monkeypatch.setattr(qt_gui, "convert_many", fake_convert_many)
    app = QApplication.instance() or QApplication([])
    window = Ebook2PDFWindow(show_dialogs=False)
    window.input_list.addItem(QListWidgetItem(str(tmp_path / "dummy.epub")))
    window.agent_prompt.setPlainText("Use British spelling in headings.")
    window.start()
    worker = window.worker
    assert worker is not None
    deadline = time.monotonic() + 10
    while worker.isRunning() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()
    assert captured["options"].agent is True
    assert captured["options"].agent_prompt == "Use British spelling in headings."
    window.close()


def test_qt_style_auto_default_and_explicit(monkeypatch, tmp_path: Path) -> None:
    from ebook2pdf import qt_gui
    from ebook2pdf.config import Style
    from ebook2pdf.pipeline import BatchResult
    from ebook2pdf.qt_gui import Ebook2PDFWindow

    captured = {}

    def fake_convert_many(sources, options, **kwargs):
        captured["options"] = options
        return BatchResult(items=[])

    monkeypatch.setattr(qt_gui, "convert_many", fake_convert_many)
    app = QApplication.instance() or QApplication([])

    def run_window(style: str | None) -> Ebook2PDFWindow:
        window = Ebook2PDFWindow(show_dialogs=False)
        window.input_list.addItem(QListWidgetItem(str(tmp_path / "dummy.epub")))
        if style is not None:
            window.style_combo.setCurrentText(style)
        window.start()
        worker = window.worker
        assert worker is not None
        deadline = time.monotonic() + 10
        while worker.isRunning() and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        app.processEvents()
        return window

    window = run_window(None)
    assert window.style_combo.itemText(0) == "auto"
    assert window.style_combo.count() == 1 + len(Style)
    assert captured["options"].style is None
    window.close()

    window = run_window("bpb")
    assert captured["options"].style is Style.BPB
    window.close()


def test_qt_widgets_have_tooltips() -> None:
    from PySide6.QtWidgets import QGroupBox, QLabel, QPushButton

    from ebook2pdf.qt_gui import Ebook2PDFWindow

    QApplication.instance() or QApplication([])
    window = Ebook2PDFWindow(show_dialogs=False)
    for widget in (
        window.input_list,
        window.output_dir,
        window.style_combo,
        window.attachments,
        window.verify,
        window.llm,
        window.agent,
        window.agent_prompt,
        window.convert_button,
        window.log,
    ):
        assert widget.toolTip(), widget
    for widget in window.findChildren(QPushButton):
        assert widget.toolTip(), widget.text()
    for widget in window.findChildren(QLabel):
        assert widget.toolTip(), widget.text()
    for widget in window.findChildren(QGroupBox):
        assert widget.toolTip(), widget.title()
    window.close()
