"""PySide6 GUI for single-book and batch conversion."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .config import Engine, Style
from .pipeline import BatchItem, BatchResult, ConvertOptions, convert_many

OPEN_FILTER = (
    "Books (*.epub *.mobi *.azw *.azw3 *.fb2 *.lit *.pdb *.pdf "
    "*.docx *.odt *.rtf *.txt);;"
    "HTML (*.html *.htm *.xhtml);;Markdown (*.md *.markdown);;"
    "All files (*)"
)


class BatchWorker(QThread):
    log = Signal(str)
    item_started = Signal(int, int, str)
    item_finished = Signal(object)
    done = Signal(object)

    def __init__(
        self,
        sources: list[str],
        output_dir: Path | None,
        options: ConvertOptions,
    ) -> None:
        super().__init__()
        self.sources = sources
        self.output_dir = output_dir
        self.options = options

    def run(self) -> None:
        try:
            batch = convert_many(
                self.sources,
                self.options,
                output_dir=self.output_dir,
                fail_fast=False,
                on_start=lambda index, total, source: self.item_started.emit(index, total, source),
                on_finish=lambda item: self.item_finished.emit(item),
            )
        except Exception as exc:  # noqa: BLE001 - report in the window
            self.log.emit(f"ERROR: {exc}")
            self.done.emit(BatchResult())
            return
        self.done.emit(batch)


class Ebook2PDFWindow(QMainWindow):
    def __init__(self, *, show_dialogs: bool = True) -> None:
        super().__init__()
        self.show_dialogs = show_dialogs
        self.setWindowTitle("ebook2pdf")
        self.setToolTip("ebook2pdf batch conversion window")
        self.resize(940, 680)
        self.worker: BatchWorker | None = None

        central = QWidget(self)
        central.setToolTip("Add books, choose a layout and convert them to PDF")
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)

        inputs_box = QGroupBox("Input books", central)
        inputs_box.setToolTip("Books and HTML directories queued for conversion")
        inputs_layout = QHBoxLayout(inputs_box)
        self.input_list = QListWidget(inputs_box)
        self.input_list.setToolTip("Queued books. Select several to remove them.")
        self.input_list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        inputs_layout.addWidget(self.input_list, 1)

        buttons = QVBoxLayout()
        for text, slot in (
            ("Add files…", self.add_files),
            ("Add folder…", self.add_folder),
            ("Remove selected", self.remove_selected),
            ("Clear", self.clear_inputs),
        ):
            button = QPushButton(text, inputs_box)
            button.setToolTip(
                {
                    "Add files…": "Choose one or more EPUB/MOBI/PDF/HTML/Markdown files",
                    "Add folder…": "Add an HTML directory or a folder of book sources",
                    "Remove selected": "Remove the selected entries from the queue",
                    "Clear": "Remove every book from the queue",
                }[text]
            )
            button.clicked.connect(slot)
            buttons.addWidget(button)
        buttons.addStretch(1)
        inputs_layout.addLayout(buttons)
        layout.addWidget(inputs_box)

        form = QGridLayout()
        output_label = QLabel("Output folder")
        output_label.setToolTip("Optional directory for generated PDFs")
        form.addWidget(output_label, 0, 0)
        self.output_dir = QLineEdit()
        self.output_dir.setToolTip(
            "Optional output directory. Leave blank to write each PDF beside its source."
        )
        self.output_dir.setPlaceholderText("Blank = write each PDF beside its source")
        form.addWidget(self.output_dir, 0, 1)
        browse_output = QPushButton("Browse…")
        browse_output.setToolTip("Choose the output directory")
        browse_output.clicked.connect(self.choose_output_dir)
        form.addWidget(browse_output, 0, 2)

        style_label = QLabel("Style")
        style_label.setToolTip("Layout template used for generated PDFs")
        form.addWidget(style_label, 1, 0)
        self.style_combo = QComboBox()
        self.style_combo.setToolTip(
            "auto detects the publisher and falls back to Manning; choose a name to override it"
        )
        self.style_combo.addItems(["auto", *[style.value for style in Style]])
        form.addWidget(self.style_combo, 1, 1)

        self.attachments = QCheckBox("Code attachments")
        self.attachments.setToolTip("Embed every code block as a saveable file plus a ZIP index")
        self.verify = QCheckBox("Verify margins")
        self.verify.setToolTip("Check text, images and drawings against page margins")
        self.verify.setChecked(True)
        self.llm = QCheckBox("Use LLM title pass")
        self.llm.setToolTip("Use a model for suspicious chapter titles and headings")
        self.agent = QCheckBox("Use repair agent")
        self.agent.setToolTip("Use the skill-guided repair agent for headings, code and layout")
        options = QHBoxLayout()
        options.addWidget(self.attachments)
        options.addWidget(self.verify)
        options.addWidget(self.llm)
        options.addWidget(self.agent)
        options.addStretch(1)
        form.addLayout(options, 2, 1, 1, 2)
        layout.addLayout(form)

        prompt_box = QGroupBox("Agent guidance / feedback (optional)", central)
        prompt_box.setToolTip("Optional corrections or guidance for the repair agent")
        prompt_layout = QVBoxLayout(prompt_box)
        self.agent_prompt = QPlainTextEdit(prompt_box)
        self.agent_prompt.setToolTip(
            "Paste feedback from a previous run or per-book guidance for the repair agent"
        )
        self.agent_prompt.setPlaceholderText(
            "Paste corrections from a previous run, e.g. 'Treat short lowercase "
            "lines in this book as code', or 'use British spelling in headings'."
        )
        self.agent_prompt.setMaximumHeight(90)
        prompt_layout.addWidget(self.agent_prompt)
        prompt_buttons = QHBoxLayout()
        load_prompt = QPushButton("Load feedback file…", prompt_box)
        load_prompt.setToolTip("Load agent guidance from a .txt or .md file")
        load_prompt.clicked.connect(self.load_agent_prompt)
        prompt_buttons.addWidget(load_prompt)
        prompt_buttons.addStretch(1)
        prompt_layout.addLayout(prompt_buttons)
        layout.addWidget(prompt_box)

        action_row = QHBoxLayout()
        action_row.addStretch(1)
        self.convert_button = QPushButton("Convert all")
        self.convert_button.setToolTip(
            "Convert every queued book sequentially; disabled while a batch runs"
        )
        self.convert_button.clicked.connect(self.start)
        action_row.addWidget(self.convert_button)
        layout.addLayout(action_row)

        self.log = QPlainTextEdit()
        self.log.setToolTip("Progress, detected styles, warnings and verification summaries")
        self.log.setReadOnly(True)
        self.log.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        layout.addWidget(self.log, 1)

        self.append(
            "Add multiple books, choose an optional output folder, then Convert all. "
            "Books are converted sequentially."
        )

    def append(self, message: str) -> None:
        self.log.appendPlainText(message)

    def add_files(self) -> None:
        names, _ = QFileDialog.getOpenFileNames(self, "Add one or more books", "", OPEN_FILTER)
        for name in names:
            self._add_path(Path(name))

    def add_folder(self) -> None:
        name = QFileDialog.getExistingDirectory(self, "Add an HTML/book directory")
        if name:
            self._add_path(Path(name))

    def _add_path(self, path: Path) -> None:
        if not path:
            return
        existing = {self.input_list.item(index).text() for index in range(self.input_list.count())}
        if str(path) not in existing:
            QListWidgetItem(str(path), self.input_list)

    def remove_selected(self) -> None:
        for item in self.input_list.selectedItems():
            self.input_list.takeItem(self.input_list.row(item))

    def clear_inputs(self) -> None:
        self.input_list.clear()

    def choose_output_dir(self) -> None:
        name = QFileDialog.getExistingDirectory(self, "Choose output directory")
        if name:
            self.output_dir.setText(name)

    def load_agent_prompt(self) -> None:
        name, _ = QFileDialog.getOpenFileName(
            self,
            "Load agent guidance/feedback",
            "",
            "Text (*.txt *.md);;All files (*)",
        )
        if not name:
            return
        try:
            self.agent_prompt.setPlainText(Path(name).read_text(encoding="utf-8"))
        except OSError as exc:
            if self.show_dialogs:
                QMessageBox.warning(self, "ebook2pdf", f"Could not read {name}: {exc}")

    def start(self) -> None:
        sources = [self.input_list.item(index).text() for index in range(self.input_list.count())]
        if not sources:
            if self.show_dialogs:
                QMessageBox.warning(self, "ebook2pdf", "Add at least one input book.")
            return
        output_dir = Path(self.output_dir.text()) if self.output_dir.text() else None
        agent_prompt = self.agent_prompt.toPlainText().strip()
        agent = self.agent.isChecked() or bool(agent_prompt)
        if agent_prompt and not self.agent.isChecked():
            self.append("Agent guidance supplied; enabling the repair agent.")
        style_text = self.style_combo.currentText()
        style = None if style_text == "auto" else Style(style_text)
        options = ConvertOptions(
            style=style,
            attachments=self.attachments.isChecked(),
            verify=self.verify.isChecked(),
            engine=Engine.LLM if self.llm.isChecked() else Engine.DETERMINISTIC,
            agent=agent,
            agent_prompt=agent_prompt,
            force=True,
        )
        self.append(
            f"Starting batch of {len(sources)} book(s); output: {output_dir or 'beside each input'}"
        )
        self.convert_button.setEnabled(False)
        self.worker = BatchWorker(sources, output_dir, options)
        self.worker.item_started.connect(self.on_item_started)
        self.worker.item_finished.connect(self.on_item_finished)
        self.worker.log.connect(self.append)
        self.worker.done.connect(self.on_done)
        self.worker.finished.connect(self.worker.deleteLater)
        self.worker.start()

    def on_item_started(self, index: int, total: int, source: str) -> None:
        self.append(f"({index}/{total}) {source}")

    def on_item_finished(self, item: BatchItem) -> None:
        if item.ok and item.result is not None:
            detail = (
                f"{item.result.render.pages} pages"
                if item.result.render is not None
                else f"{len(item.result.book.chapters)} chapters"
            )
            self.append(
                f"OK {item.output} (style={item.result.style.value}"
                f"{' auto' if item.result.style_auto else ''}, "
                f"{detail}, {item.elapsed:.1f}s)"
            )
            for warning in item.result.warnings:
                self.append(f"warning: {warning}")
        else:
            self.append(f"FAIL {item.source}: {item.error}")

    def on_done(self, batch: BatchResult) -> None:
        self.convert_button.setEnabled(True)
        self.worker = None
        if not batch.items:
            self.append("ERROR: the batch did not start.")
            if self.show_dialogs:
                QMessageBox.critical(self, "ebook2pdf", "The batch could not be started.")
            return
        self.append(
            f"Batch finished: {len(batch.successes)}/{len(batch.items)} succeeded "
            f"in {batch.elapsed:.1f}s"
        )
        if batch.failures:
            if self.show_dialogs:
                QMessageBox.warning(
                    self,
                    "ebook2pdf",
                    f"{len(batch.failures)} of {len(batch.items)} conversions failed.\n"
                    "See the log for details.",
                )
        elif self.show_dialogs:
            QMessageBox.information(
                self, "ebook2pdf", f"All {len(batch.items)} conversions completed."
            )

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override
        if self.worker is not None and self.worker.isRunning():
            self.worker.quit()
            self.worker.wait(5000)
        super().closeEvent(event)


def launch_qt_gui() -> None:
    app = QApplication.instance() or QApplication(sys.argv)
    window = Ebook2PDFWindow()
    window.show()
    app.exec()
