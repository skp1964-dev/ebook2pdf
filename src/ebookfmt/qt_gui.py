"""PySide6 single-document GUI for conversion, web fetching and the learning journal."""

from __future__ import annotations

import sys
from pathlib import Path
from urllib.parse import urlparse

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QAction, QColor, QFontDatabase, QKeySequence, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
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
    QSpinBox,
    QSplitter,
    QStyleFactory,
    QTabWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from .config import Engine, Style
from .errors import Ebook2PDFError
from .exporters import OutputFormat, resolve_output_format
from .fetch import FetchOutput, fetch_target_path, fetch_to_output
from .learning import (
    JournalError,
    LearningEntry,
    add_entry,
    export_lessons,
    journal_path,
    list_entries,
    sanitize_text,
)
from .pipeline import BatchItem, BatchResult, ConvertOptions, convert_many

OPEN_FILTER = (
    "Books (*.epub *.mobi *.azw *.azw3 *.fb2 *.lit *.pdb *.pdf "
    "*.docx *.odt *.txt);;"
    "HTML (*.html *.htm *.xhtml);;Markdown (*.md *.markdown);;"
    "All files (*)"
)


def _apply_dark_theme(app: QApplication) -> None:
    """Apply a consistent dark palette instead of inheriting the desktop theme."""
    fusion = QStyleFactory.create("Fusion")
    if fusion is not None:
        app.setStyle(fusion)

    palette = app.palette()
    colors = {
        QPalette.ColorRole.Window: QColor("#1e1f22"),
        QPalette.ColorRole.WindowText: QColor("#e6e8eb"),
        QPalette.ColorRole.Base: QColor("#17181b"),
        QPalette.ColorRole.AlternateBase: QColor("#24262a"),
        QPalette.ColorRole.ToolTipBase: QColor("#303238"),
        QPalette.ColorRole.ToolTipText: QColor("#f2f3f5"),
        QPalette.ColorRole.Text: QColor("#e6e8eb"),
        QPalette.ColorRole.Button: QColor("#2c2f34"),
        QPalette.ColorRole.ButtonText: QColor("#e6e8eb"),
        QPalette.ColorRole.BrightText: QColor("#ff6b6b"),
        QPalette.ColorRole.Link: QColor("#8ab4f8"),
        QPalette.ColorRole.Highlight: QColor("#4c8bf5"),
        QPalette.ColorRole.HighlightedText: QColor("#111318"),
        QPalette.ColorRole.PlaceholderText: QColor("#979ca5"),
        QPalette.ColorRole.Light: QColor("#464a51"),
        QPalette.ColorRole.Midlight: QColor("#35383e"),
        QPalette.ColorRole.Mid: QColor("#303339"),
        QPalette.ColorRole.Dark: QColor("#191a1d"),
        QPalette.ColorRole.Shadow: QColor("#0b0c0e"),
    }
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        for role, color in colors.items():
            palette.setColor(group, role, color)

    disabled_colors = {
        QPalette.ColorRole.WindowText: QColor("#858991"),
        QPalette.ColorRole.Text: QColor("#858991"),
        QPalette.ColorRole.ButtonText: QColor("#858991"),
        QPalette.ColorRole.PlaceholderText: QColor("#737780"),
        QPalette.ColorRole.Highlight: QColor("#35383e"),
        QPalette.ColorRole.HighlightedText: QColor("#a6aab1"),
        QPalette.ColorRole.Link: QColor("#78808c"),
    }
    for role, color in colors.items():
        palette.setColor(QPalette.ColorGroup.Disabled, role, color)
    for role, color in disabled_colors.items():
        palette.setColor(QPalette.ColorGroup.Disabled, role, color)
    app.setPalette(palette)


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


class FetchWorker(QThread):
    log = Signal(str)
    done = Signal(object, str)

    def __init__(
        self,
        url: str,
        output: Path,
        output_format: OutputFormat,
        *,
        title: str,
        author: str,
        max_pages: int,
        depth: int,
        delay: float,
        force: bool,
    ) -> None:
        super().__init__()
        self.url = url
        self.output = output
        self.output_format = output_format
        self.title = title
        self.author = author
        self.max_pages = max_pages
        self.depth = depth
        self.delay = delay
        self.force = force

    def run(self) -> None:
        try:
            result = fetch_to_output(
                self.url,
                self.output,
                self.output_format,
                options=ConvertOptions(force=self.force),
                title=self.title or None,
                author=self.author or None,
                max_pages=self.max_pages,
                depth=self.depth,
                delay=self.delay,
                follow_robots=True,
                aggressive=False,
                on_progress=lambda event: self.log.emit(sanitize_text(event.detail or event.stage)),
            )
        except Exception as exc:  # noqa: BLE001 - report in the window
            self.done.emit(None, str(exc))
            return
        self.done.emit(result, "")


class LearningEntryDialog(QDialog):
    """Dialog for one manually curated journal record."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Record a reviewed lesson")
        self.setMinimumWidth(520)
        self.category = QLineEdit()
        self.category.setPlaceholderText("e.g. fetch, layout, packaging")
        self.symptom = QPlainTextEdit()
        self.resolution = QPlainTextEdit()
        self.lesson = QPlainTextEdit()
        for field in (self.symptom, self.resolution, self.lesson):
            field.setMaximumHeight(78)
        self.verified = QCheckBox("Verified; include in future lesson exports")
        self.verified.setToolTip("Only verified lessons are exported for future agent sessions.")

        form = QFormLayout()
        form.addRow("Category", self.category)
        form.addRow("Symptom", self.symptom)
        form.addRow("Resolution", self.resolution)
        form.addRow("Reusable lesson", self.lesson)
        form.addRow("", self.verified)

        privacy = QLabel(
            "Entries are stored locally. URLs, email addresses, home usernames and common "
            "credential assignments are redacted before storage."
        )
        privacy.setWordWrap(True)
        privacy.setToolTip("Journal text is sanitized locally before it is written.")
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(privacy)
        layout.addWidget(buttons)

    def values(self) -> tuple[str, str, str, str, bool]:
        return (
            self.category.text(),
            self.symptom.toPlainText(),
            self.resolution.toPlainText(),
            self.lesson.toPlainText(),
            self.verified.isChecked(),
        )


class Ebook2PDFWindow(QMainWindow):
    def __init__(self, *, show_dialogs: bool = True) -> None:
        application = QApplication.instance()
        if isinstance(application, QApplication):
            _apply_dark_theme(application)
        super().__init__()
        self.show_dialogs = show_dialogs
        self.setWindowTitle("ebookfmt")
        self.setToolTip("ebookfmt single-document desktop application")
        self.resize(1120, 780)
        self.worker: BatchWorker | None = None
        self.fetch_worker: FetchWorker | None = None

        self.tabs = QTabWidget(self)
        self.tabs.setObjectName("workTabs")
        self.tabs.addTab(self._build_convert_page(), "Convert")
        self.tabs.addTab(self._build_fetch_page(), "Fetch")
        self.tabs.addTab(self._build_journal_page(), "Learning Journal")
        self.setCentralWidget(self.tabs)

        self.log = QPlainTextEdit(self)
        self.log.setObjectName("activityLog")
        self.log.setToolTip("Progress, warnings and verification summaries")
        self.log.setReadOnly(True)
        self.log.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.activity_dock = QDockWidget("Activity", self)
        self.activity_dock.setObjectName("activityDock")
        self.activity_dock.setToolTip("Dockable progress and diagnostic messages")
        self.activity_dock.setWidget(self.log)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.activity_dock)

        self._create_actions()
        self._create_menus()
        self._create_toolbar()
        self.statusBar().showMessage("Ready")
        self.append(
            "Choose a work tab. Conversion, fetching and journal actions are available "
            "from the menus and toolbar."
        )
        self.refresh_journal()

    def _build_convert_page(self) -> QWidget:
        page = QWidget(self)
        page.setToolTip("Queue books and set conversion options")
        outer = QVBoxLayout(page)
        splitter = QSplitter(Qt.Orientation.Horizontal, page)

        sources_box = QGroupBox("Sources", page)
        sources_box.setToolTip("Books and directories queued for PDF conversion")
        sources_layout = QVBoxLayout(sources_box)
        self.input_list = QListWidget(sources_box)
        self.input_list.setToolTip("Queued inputs. Select several to remove them.")
        self.input_list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        sources_layout.addWidget(self.input_list, 1)
        source_actions = QHBoxLayout()
        for text, slot, tip in (
            ("Add files…", self.add_files, "Choose one or more books"),
            ("Add folder…", self.add_folder, "Add a book or HTML directory"),
            ("Remove", self.remove_selected, "Remove selected queue entries"),
            ("Clear", self.clear_inputs, "Clear the input queue"),
        ):
            button = QPushButton(text, sources_box)
            button.setToolTip(tip)
            button.clicked.connect(slot)
            source_actions.addWidget(button)
        sources_layout.addLayout(source_actions)
        splitter.addWidget(sources_box)

        settings_box = QGroupBox("Conversion setup", page)
        settings_box.setToolTip("Output, layout and optional repair settings")
        settings_layout = QVBoxLayout(settings_box)
        self.settings_tabs = QTabWidget(settings_box)
        output_page = QWidget(self.settings_tabs)
        output_form = QFormLayout(output_page)
        self.output_dir = QLineEdit()
        self.output_dir.setToolTip("Optional directory for generated PDFs")
        self.output_dir.setPlaceholderText("Blank = beside each source")
        output_row = QHBoxLayout()
        output_row.addWidget(self.output_dir, 1)
        browse_output = QPushButton("Browse…", output_page)
        browse_output.setToolTip("Choose the output directory")
        browse_output.clicked.connect(self.choose_output_dir)
        output_row.addWidget(browse_output)
        output_form.addRow(
            self._label("Output folder", "Optional destination directory"), output_row
        )

        self.style_combo = QComboBox(output_page)
        self.style_combo.setToolTip("Auto detects the publisher; choose a name to override it")
        self.style_combo.addItems(["auto", *[style.value for style in Style]])
        output_form.addRow(
            self._label("Layout style", "Layout template for the PDF"), self.style_combo
        )
        self.attachments = QCheckBox("Code attachments", output_page)
        self.attachments.setToolTip("Embed code blocks as saveable files plus a ZIP index")
        self.verify = QCheckBox("Verify margins", output_page)
        self.verify.setToolTip("Check text, images and drawings against page margins")
        self.verify.setChecked(True)
        output_form.addRow(
            self._label("Options", "Optional PDF attachments and margin verification"),
            self._checkbox_row(self.attachments, self.verify),
        )
        self.settings_tabs.addTab(output_page, "Output")

        repair_page = QWidget(self.settings_tabs)
        repair_layout = QVBoxLayout(repair_page)
        self.llm = QCheckBox("Use LLM title pass", repair_page)
        self.llm.setToolTip("Use a model to repair suspicious chapter titles and headings")
        self.agent = QCheckBox("Use repair agent", repair_page)
        self.agent.setToolTip("Use the skill-guided agent for headings, code and layout")
        repair_layout.addWidget(self.llm)
        repair_layout.addWidget(self.agent)
        repair_layout.addWidget(
            self._label("Agent guidance / feedback", "Optional per-book agent guidance")
        )
        self.agent_prompt = QPlainTextEdit(repair_page)
        self.agent_prompt.setToolTip("Optional corrections or guidance for the repair agent")
        self.agent_prompt.setPlaceholderText(
            "Optional corrections from a previous run or guidance for this book."
        )
        self.agent_prompt.setMaximumHeight(120)
        repair_layout.addWidget(self.agent_prompt)
        load_prompt = QPushButton("Load guidance file…", repair_page)
        load_prompt.setToolTip("Load agent guidance from a .txt or .md file")
        load_prompt.clicked.connect(self.load_agent_prompt)
        repair_layout.addWidget(load_prompt)
        repair_layout.addStretch(1)
        self.settings_tabs.addTab(repair_page, "Repair")
        settings_layout.addWidget(self.settings_tabs)
        splitter.addWidget(settings_box)
        splitter.setStretchFactor(0, 5)
        splitter.setStretchFactor(1, 6)
        outer.addWidget(splitter, 1)

        action_row = QHBoxLayout()
        action_row.addStretch(1)
        self.convert_button = QPushButton("Convert queue", page)
        self.convert_button.setToolTip("Convert queued books sequentially")
        self.convert_button.clicked.connect(self.start)
        action_row.addWidget(self.convert_button)
        outer.addLayout(action_row)
        return page

    def _build_fetch_page(self) -> QWidget:
        page = QWidget(self)
        page.setToolTip("Fetch a public web page or documentation site into a book file")
        outer = QVBoxLayout(page)
        fetch_box = QGroupBox("Web source", page)
        fetch_box.setToolTip("URL and output settings for a polite web fetch")
        form = QFormLayout(fetch_box)

        self.fetch_url = QLineEdit(fetch_box)
        self.fetch_url.setToolTip("Starting URL; the crawler stays on this host and path scope")
        self.fetch_url.setPlaceholderText("https://docs.example.com/guide/")
        form.addRow(self._label("Starting URL", "HTTP or HTTPS URL to fetch"), self.fetch_url)

        self.fetch_format = QComboBox(fetch_box)
        self.fetch_format.setToolTip("Final file format")
        self.fetch_format.addItems([fmt.value for fmt in OutputFormat])
        form.addRow(
            self._label("Format", "PDF, EPUB, HTML, ODT, Typst, LaTeX or DOCX"), self.fetch_format
        )

        self.fetch_output = QLineEdit(fetch_box)
        self.fetch_output.setToolTip("Optional destination; blank derives a filename from the URL")
        self.fetch_output.setPlaceholderText("Blank = derive from URL and selected format")
        output_row = QHBoxLayout()
        output_row.addWidget(self.fetch_output, 1)
        browse_fetch_output = QPushButton("Browse…", fetch_box)
        browse_fetch_output.setToolTip("Choose a destination file")
        browse_fetch_output.clicked.connect(self.choose_fetch_output)
        output_row.addWidget(browse_fetch_output)
        form.addRow(self._label("Destination", "Output file path"), output_row)

        self.fetch_title = QLineEdit(fetch_box)
        self.fetch_title.setToolTip("Optional title override")
        form.addRow(self._label("Title", "Optional title override"), self.fetch_title)
        self.fetch_author = QLineEdit(fetch_box)
        self.fetch_author.setToolTip("Optional author override")
        form.addRow(self._label("Author", "Optional author override"), self.fetch_author)

        limits = QGroupBox("Polite crawl limits", page)
        limits.setToolTip("Bound site discovery; robots.txt is always honored in the GUI")
        limit_form = QGridLayout(limits)
        self.fetch_max_pages = QSpinBox(limits)
        self.fetch_max_pages.setRange(1, 200)
        self.fetch_max_pages.setValue(80)
        self.fetch_max_pages.setToolTip("Maximum pages to include, up to 200")
        self.fetch_depth = QSpinBox(limits)
        self.fetch_depth.setRange(0, 8)
        self.fetch_depth.setValue(4)
        self.fetch_depth.setToolTip("Maximum discovery depth, up to 8")
        self.fetch_delay = QDoubleSpinBox(limits)
        self.fetch_delay.setRange(0.5, 10.0)
        self.fetch_delay.setSingleStep(0.5)
        self.fetch_delay.setValue(0.5)
        self.fetch_delay.setSuffix(" s")
        self.fetch_delay.setToolTip("Minimum delay between requests to the same host")
        limit_form.addWidget(self._label("Maximum pages", "Bound total pages"), 0, 0)
        limit_form.addWidget(self.fetch_max_pages, 0, 1)
        limit_form.addWidget(self._label("Depth", "Bound link traversal depth"), 0, 2)
        limit_form.addWidget(self.fetch_depth, 0, 3)
        limit_form.addWidget(self._label("Request delay", "Minimum same-host delay"), 0, 4)
        limit_form.addWidget(self.fetch_delay, 0, 5)

        self.fetch_button = QPushButton("Fetch to file", page)
        self.fetch_button.setToolTip("Fetch with robots.txt and host/path boundaries respected")
        self.fetch_button.clicked.connect(self.start_fetch)
        outer.addWidget(fetch_box)
        outer.addWidget(limits)
        outer.addWidget(self.fetch_button, 0, Qt.AlignmentFlag.AlignRight)
        outer.addStretch(1)
        return page

    def _build_journal_page(self) -> QWidget:
        page = QWidget(self)
        page.setToolTip("Review local notes and export only verified lessons")
        outer = QVBoxLayout(page)
        self.journal_info = QLabel(page)
        self.journal_info.setWordWrap(True)
        self.journal_info.setToolTip("Journal path, privacy behavior and retention limit")
        outer.addWidget(self.journal_info)

        splitter = QSplitter(Qt.Orientation.Horizontal, page)
        self.journal_list = QListWidget(splitter)
        self.journal_list.setToolTip("Recent local learning journal records")
        self.journal_list.currentItemChanged.connect(self.show_journal_entry)
        self.journal_detail = QPlainTextEdit(splitter)
        self.journal_detail.setReadOnly(True)
        self.journal_detail.setToolTip("Sanitized symptom, resolution and reusable lesson")
        splitter.addWidget(self.journal_list)
        splitter.addWidget(self.journal_detail)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 5)
        outer.addWidget(splitter, 1)

        actions = QHBoxLayout()
        actions.addStretch(1)
        self.journal_refresh_button = QPushButton("Refresh", page)
        self.journal_refresh_button.setToolTip("Reload the local journal")
        self.journal_refresh_button.clicked.connect(self.refresh_journal)
        self.journal_add_button = QPushButton("Record lesson…", page)
        self.journal_add_button.setToolTip("Manually record a failure, resolution and lesson")
        self.journal_add_button.clicked.connect(self.add_journal_entry)
        self.journal_export_button = QPushButton("Export verified lessons…", page)
        self.journal_export_button.setToolTip(
            "Write verified lessons as a sanitized Markdown handoff"
        )
        self.journal_export_button.clicked.connect(self.export_journal)
        actions.addWidget(self.journal_refresh_button)
        actions.addWidget(self.journal_add_button)
        actions.addWidget(self.journal_export_button)
        outer.addLayout(actions)
        return page

    @staticmethod
    def _label(text: str, tooltip: str) -> QLabel:
        label = QLabel(text)
        label.setToolTip(tooltip)
        return label

    @staticmethod
    def _checkbox_row(*checks: QCheckBox) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        for check in checks:
            layout.addWidget(check)
        layout.addStretch(1)
        return row

    def _create_actions(self) -> None:
        self.add_files_action = self._action("Add Files…", self.add_files, "Open book files")
        self.add_files_action.setShortcut(QKeySequence.StandardKey.Open)
        self.add_folder_action = self._action("Add Folder…", self.add_folder, "Add a source folder")
        self.convert_action = self._action("Convert Queue", self.start, "Convert queued books")
        self.fetch_action = self._action("Fetch URL", self.show_fetch_tab, "Open the web fetch tab")
        self.new_lesson_action = self._action(
            "Record Lesson…", self.start_new_journal_entry, "Record a reviewed fix and lesson"
        )
        self.refresh_journal_action = self._action(
            "Refresh Journal", self.refresh_journal, "Reload local journal records"
        )
        self.export_journal_action = self._action(
            "Export Verified Lessons…", self.export_journal, "Export lessons for a future iteration"
        )
        self.exit_action = self._action("Exit", self.close, "Close ebookfmt")
        self.exit_action.setShortcut(QKeySequence.StandardKey.Quit)

    def _create_menus(self) -> None:
        file_menu = self.menuBar().addMenu("&File")
        file_menu.addAction(self.add_files_action)
        file_menu.addAction(self.add_folder_action)
        file_menu.addSeparator()
        file_menu.addAction(self.exit_action)

        run_menu = self.menuBar().addMenu("&Run")
        run_menu.addAction(self.convert_action)
        run_menu.addAction(self.fetch_action)

        tools_menu = self.menuBar().addMenu("&Tools")
        tools_menu.addAction(self.new_lesson_action)
        tools_menu.addAction(self.refresh_journal_action)
        tools_menu.addAction(self.export_journal_action)

        view_menu = self.menuBar().addMenu("&View")
        view_menu.addAction(self.activity_dock.toggleViewAction())

        help_menu = self.menuBar().addMenu("&Help")
        about_action = self._action("About ebookfmt", self.show_about, "About this application")
        help_menu.addAction(about_action)

    def _create_toolbar(self) -> None:
        toolbar = QToolBar("Main", self)
        toolbar.setObjectName("mainToolBar")
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        toolbar.setMovable(True)
        toolbar.addAction(self.add_files_action)
        toolbar.addSeparator()
        toolbar.addAction(self.convert_action)
        toolbar.addAction(self.fetch_action)
        toolbar.addSeparator()
        toolbar.addAction(self.new_lesson_action)
        self.addToolBar(toolbar)

    def _action(self, text: str, slot, status_tip: str) -> QAction:
        action = QAction(text, self)
        action.setStatusTip(status_tip)
        action.triggered.connect(slot)
        return action

    def append(self, message: str) -> None:
        self.log.appendPlainText(message)

    def add_files(self) -> None:
        names, _ = QFileDialog.getOpenFileNames(self, "Add one or more books", "", OPEN_FILTER)
        for name in names:
            self._add_path(Path(name))

    def add_folder(self) -> None:
        name = QFileDialog.getExistingDirectory(self, "Add a book or HTML directory")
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
            self._report_error(f"Could not read {name}: {exc}")

    def start(self) -> None:
        sources = [self.input_list.item(index).text() for index in range(self.input_list.count())]
        if not sources:
            self._report_error("Add at least one input book.")
            return
        output_dir = Path(self.output_dir.text()) if self.output_dir.text() else None
        agent_prompt = self.agent_prompt.toPlainText().strip()
        agent = self.agent.isChecked() or bool(agent_prompt)
        if agent_prompt and not self.agent.isChecked():
            self.append("Agent guidance supplied; enabling the repair agent.")
        if agent and not self.llm.isChecked():
            self.llm.setChecked(True)
            self.append("Repair agent enabled; enabling LLM engine.")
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
            f"Starting batch of {len(sources)} book(s); "
            f"output: {output_dir or 'beside each source'}" + ("; agent: on" if agent else "")
        )
        self.convert_button.setEnabled(False)
        self.convert_action.setEnabled(False)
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
        self.convert_action.setEnabled(True)
        self.worker = None
        if not batch.items:
            self.append("ERROR: the batch did not start.")
            self._report_error("The conversion batch could not be started.")
            return
        self.append(
            f"Batch finished: {len(batch.successes)}/{len(batch.items)} succeeded "
            f"in {batch.elapsed:.1f}s"
        )
        agent_items = [
            item
            for item in batch.items
            if item.result is not None and any("agent" in w.lower() for w in item.result.warnings)
        ]
        if agent_items:
            self.append(f"Agent: {len(agent_items)} book(s) reviewed by the repair agent")
        if batch.failures and self.show_dialogs:
            QMessageBox.warning(
                self,
                "ebookfmt",
                f"{len(batch.failures)} of {len(batch.items)} conversions failed. "
                "See Activity for details.",
            )
        elif not batch.failures and self.show_dialogs:
            QMessageBox.information(
                self, "ebookfmt", f"All {len(batch.items)} conversions completed."
            )

    def show_fetch_tab(self) -> None:
        self.tabs.setCurrentIndex(1)
        self.fetch_url.setFocus()

    def choose_fetch_output(self) -> None:
        url = self.fetch_url.text().strip()
        try:
            suggested = (
                fetch_target_path(url, self.fetch_format.currentText()) if url else Path.cwd()
            )
        except Ebook2PDFError:
            suggested = Path.cwd()
        formats = {
            OutputFormat.PDF: "PDF (*.pdf)",
            OutputFormat.EPUB: "EPUB (*.epub)",
            OutputFormat.HTML: "HTML (*.html)",
            OutputFormat.ODT: "ODT (*.odt)",
            OutputFormat.DOCX: "DOCX (*.docx)",
            OutputFormat.TYPST: "Typst (*.typ)",
            OutputFormat.LATEX: "LaTeX (*.tex)",
        }
        selected = OutputFormat(self.fetch_format.currentText())
        file_filter = formats[selected]
        name, _ = QFileDialog.getSaveFileName(
            self, "Choose fetched output", str(suggested), file_filter
        )
        if name:
            self.fetch_output.setText(name)

    def start_fetch(self) -> None:
        url = self.fetch_url.text().strip()
        parts = urlparse(url)
        if parts.scheme not in {"http", "https"} or not parts.netloc:
            self._report_error("Enter a complete HTTP or HTTPS URL.")
            return
        if parts.username or parts.password:
            self._report_error("Remove embedded credentials from the URL before fetching.")
            return
        try:
            selected_format = OutputFormat(self.fetch_format.currentText())
            target = (
                Path(self.fetch_output.text())
                if self.fetch_output.text().strip()
                else fetch_target_path(url, selected_format)
            )
            output_format = resolve_output_format(target, selected_format)
        except (ValueError, Ebook2PDFError) as exc:
            self._report_error(str(exc))
            return
        if target.exists() and self.show_dialogs:
            answer = QMessageBox.question(
                self,
                "Overwrite output?",
                f"{target} already exists. Replace it?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.append(f"Fetching from {parts.hostname or 'website'} → {target}")
        self.fetch_button.setEnabled(False)
        self.fetch_action.setEnabled(False)
        self.fetch_worker = FetchWorker(
            url,
            target,
            output_format,
            title=self.fetch_title.text().strip(),
            author=self.fetch_author.text().strip(),
            max_pages=self.fetch_max_pages.value(),
            depth=self.fetch_depth.value(),
            delay=self.fetch_delay.value(),
            force=target.exists(),
        )
        self.fetch_worker.log.connect(self.append)
        self.fetch_worker.done.connect(self.on_fetch_done)
        self.fetch_worker.finished.connect(self.fetch_worker.deleteLater)
        self.fetch_worker.start()

    def on_fetch_done(self, result: object, error: str) -> None:
        self.fetch_button.setEnabled(True)
        self.fetch_action.setEnabled(True)
        self.fetch_worker = None
        if error:
            safe_error = sanitize_text(error)
            self.append(f"FETCH FAILED: {safe_error}")
            self._report_error(safe_error)
            self.statusBar().showMessage("Fetch failed", 5000)
            return
        if not isinstance(result, FetchOutput):
            self._report_error("Fetch returned an unexpected result.")
            return
        detail = f"{result.chapters} chapters"
        if result.pages is not None:
            detail += f", {result.pages} pages"
        self.append(f"FETCHED {result.output} ({detail})")
        self.statusBar().showMessage(f"Wrote {result.output}", 8000)

    def refresh_journal(self) -> None:
        self.journal_info.setText(
            f"Local journal: {journal_path()} — up to 100 entries. "
            "Text is sanitized before storage; "
            "only verified lessons are exported. No conversion errors are recorded automatically."
        )
        try:
            entries = list_entries()
        except JournalError as exc:
            self._report_error(str(exc))
            return
        self.journal_list.clear()
        for entry in reversed(entries):
            marker = "verified" if entry.verified else "unverified"
            item = QListWidgetItem(f"{entry.created_at[:10]} · {entry.category} · {marker}")
            item.setData(Qt.ItemDataRole.UserRole, entry)
            item.setToolTip(entry.symptom)
            self.journal_list.addItem(item)
        if not entries:
            self.journal_detail.setPlainText(
                "No journal entries yet. Record a resolved issue and reusable lesson."
            )

    def show_journal_entry(
        self, current: QListWidgetItem | None, _previous: QListWidgetItem | None
    ) -> None:
        if current is None:
            return
        entry = current.data(Qt.ItemDataRole.UserRole)
        if not isinstance(entry, LearningEntry):
            return
        self.journal_detail.setPlainText(
            f"Category: {entry.category}\n"
            f"Date: {entry.created_at}\n"
            f"Verified: {'yes' if entry.verified else 'no'}\n\n"
            f"Symptom\n{entry.symptom}\n\n"
            f"Resolution\n{entry.resolution}\n\n"
            f"Reusable lesson\n{entry.lesson}"
        )

    def start_new_journal_entry(self) -> None:
        self.tabs.setCurrentIndex(2)
        self.add_journal_entry()

    def add_journal_entry(self) -> None:
        dialog = LearningEntryDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        category, symptom, resolution, lesson, verified = dialog.values()
        try:
            add_entry(
                category=category,
                symptom=symptom,
                resolution=resolution,
                lesson=lesson,
                verified=verified,
            )
        except JournalError as exc:
            self._report_error(str(exc))
            return
        self.append(f"Recorded a sanitized lesson in {journal_path()}")
        self.refresh_journal()
        self.statusBar().showMessage("Journal entry recorded", 5000)

    def export_journal(self) -> None:
        name, _ = QFileDialog.getSaveFileName(
            self,
            "Export verified lessons",
            str(Path.cwd() / "ebookfmt-lessons.md"),
            "Markdown (*.md)",
        )
        if not name:
            return
        output = Path(name)
        if output.exists() and self.show_dialogs:
            answer = QMessageBox.question(
                self,
                "Overwrite export?",
                f"{output} already exists. Replace it?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        try:
            count = export_lessons(output)
        except JournalError as exc:
            self._report_error(str(exc))
            return
        self.append(f"Exported {count} verified lesson(s) to {output}")
        self.statusBar().showMessage(f"Exported {count} lesson(s)", 5000)

    def show_about(self) -> None:
        QMessageBox.about(
            self,
            "About ebookfmt",
            "ebookfmt converts technical books into clean, readable PDFs and other formats.\n\n"
            "Qt desktop interface; web fetching is polite and bounded by default.",
        )

    def _report_error(self, message: str) -> None:
        self.append(f"ERROR: {message}")
        if self.show_dialogs:
            QMessageBox.warning(self, "ebookfmt", message)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override
        for worker in (self.worker, self.fetch_worker):
            if worker is not None and worker.isRunning():
                worker.quit()
                worker.wait(5000)
        super().closeEvent(event)


def launch_qt_gui() -> None:
    app = QApplication.instance() or QApplication(sys.argv)
    window = Ebook2PDFWindow()
    window.show()
    app.exec()
