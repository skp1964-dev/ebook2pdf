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
