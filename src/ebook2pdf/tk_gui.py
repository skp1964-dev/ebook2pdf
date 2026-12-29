"""Tk GUI for single-book and batch conversion."""

from __future__ import annotations

import queue
import threading
from pathlib import Path

from .config import Engine, Style
from .pipeline import BatchResult, ConvertOptions, convert_many


def launch_tk_gui() -> None:
    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox, ttk
    except ImportError as exc:  # pragma: no cover - platform dependent
        raise RuntimeError(
            "Tk is not available. Install python3-tk to use the GUI, or use the CLI."
        ) from exc

    class ToolTip:
        def __init__(self, widget, text):
            self.widget = widget
            self.text = text
            self.tip = None
            self.after_id = None
            widget.bind("<Enter>", self._schedule, add="+")
            widget.bind("<Leave>", self._hide, add="+")
            widget.bind("<ButtonPress>", self._hide, add="+")

        def _schedule(self, _event=None):
            self._cancel()
            self.after_id = self.widget.after(500, self._show)

        def _cancel(self):
            if self.after_id is not None:
                self.widget.after_cancel(self.after_id)
                self.after_id = None

        def _show(self):
            if self.tip is not None:
                return
            x = self.widget.winfo_rootx() + 18
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
            self.tip = tk.Toplevel(self.widget)
            self.tip.wm_overrideredirect(True)
            self.tip.wm_geometry(f"+{x}+{y}")
            label = tk.Label(
                self.tip,
                text=self.text,
                justify="left",
                background="#ffffe1",
                relief="solid",
                borderwidth=1,
                wraplength=360,
                padx=6,
                pady=4,
            )
            label.pack()

        def _hide(self, _event=None):
            self._cancel()
            if self.tip is not None:
                self.tip.destroy()
                self.tip = None

    tooltips: list[ToolTip] = []

    def tip(widget, text):
        tooltips.append(ToolTip(widget, text))
        return widget

    root = tk.Tk()
    root.title("ebook2pdf")
    root.geometry("900x650")
    tip(root, "ebook2pdf batch conversion window")

    output_dir_var = tk.StringVar()
    style_var = tk.StringVar(value="auto")
    attachments_var = tk.BooleanVar(value=False)
    verify_var = tk.BooleanVar(value=True)
    llm_var = tk.BooleanVar(value=False)
    agent_var = tk.BooleanVar(value=False)
    inputs: list[Path] = []
    events: queue.Queue[tuple[str, object]] = queue.Queue()

    frame = ttk.Frame(root, padding=12)
    frame.pack(fill="both", expand=True)
    tip(frame, "Add books, choose a layout and convert them to PDF")
    agent_prompt_text = tip(
        tk.Text(frame, height=4, wrap="word"),
        "Paste feedback from a previous run or per-book guidance for the repair agent",
    )

    log = tip(
        tk.Text(frame, height=16, wrap="word"),
        "Progress, detected styles, warnings and verification summaries",
    )
    log.configure(state="disabled")

    def append(message: str) -> None:
        events.put(("log", message))

    def poll() -> None:
        while True:
            try:
                kind, payload = events.get_nowait()
            except queue.Empty:
                break
            if kind == "log":
                log.configure(state="normal")
                log.insert("end", str(payload) + "\n")
                log.see("end")
                log.configure(state="disabled")
            elif kind == "batch":
                finish_batch(payload)  # type: ignore[arg-type]
        root.after(100, poll)

    def refresh_inputs() -> None:
        listbox.delete(0, tk.END)
        for path in inputs:
            listbox.insert(tk.END, str(path))

    def add_files() -> None:
        names = filedialog.askopenfilenames(
            title="Add one or more books",
            filetypes=[
                (
                    "Books",
                    "*.epub *.mobi *.azw *.azw3 *.fb2 *.lit *.pdb *.pdf *.docx *.odt *.rtf *.txt",
                ),
                ("HTML", "*.html *.htm *.xhtml"),
                ("Markdown", "*.md *.markdown"),
                ("All files", "*"),
            ],
        )
        for name in names:
            path = Path(name)
            if path not in inputs:
                inputs.append(path)
        refresh_inputs()

    def add_folder() -> None:
        name = filedialog.askdirectory(title="Add an HTML/book directory")
        if name:
            path = Path(name)
            if path not in inputs:
                inputs.append(path)
            refresh_inputs()

    def remove_selected() -> None:
        selected = sorted(listbox.curselection(), reverse=True)
        for index in selected:
            del inputs[index]
        refresh_inputs()

    def clear_inputs() -> None:
        inputs.clear()
        refresh_inputs()

    def choose_output_dir() -> None:
        name = filedialog.askdirectory(title="Choose output directory")
        if name:
            output_dir_var.set(name)

    def finish_batch(batch: BatchResult) -> None:
        if not batch.items:
            append("ERROR: the batch did not start; see the log.")
            messagebox.showerror("ebook2pdf", "The batch could not be started.")
            return
        append(
            f"Batch finished: {len(batch.successes)}/{len(batch.items)} succeeded "
            f"in {batch.elapsed:.1f}s"
        )
        for item in batch.failures:
            append(f"FAILED: {item.source}: {item.error}")
        if batch.failures:
            messagebox.showwarning(
                "ebook2pdf",
                f"{len(batch.failures)} of {len(batch.items)} conversions failed.\n"
                "See the log for details.",
            )
        else:
            messagebox.showinfo(
                "ebook2pdf",
                f"All {len(batch.items)} conversions completed.",
            )

    def item_finished(item) -> None:
        if not item.ok or item.result is None:
            append(f"FAIL {item.source}: {item.error}")
            return
        result = item.result
        detail = (
            f"{result.render.pages} pages"
            if result.render is not None
            else f"{len(result.book.chapters)} chapters"
        )
        append(
            f"OK {item.output} (style={result.style.value}"
            f"{' auto' if result.style_auto else ''}, {detail}, {item.elapsed:.1f}s)"
        )

    def worker(
        sources: list[Path],
        output_dir: Path | None,
        style: Style,
        attachments: bool,
        verify: bool,
        engine: Engine,
        agent: bool,
        agent_prompt: str,
    ) -> None:
        try:
            batch = convert_many(
                [str(source) for source in sources],
                ConvertOptions(
                    style=style,
                    attachments=attachments,
                    verify=verify,
                    engine=engine,
                    agent=agent,
                    agent_prompt=agent_prompt,
                    force=True,
                ),
                output_dir=output_dir,
                fail_fast=False,
                on_start=lambda index, total, source: append(f"({index}/{total}) {source}"),
                on_finish=item_finished,
            )
        except Exception as exc:  # noqa: BLE001 - report to the GUI
            events.put(("log", f"ERROR: {exc}"))
            events.put(
                (
                    "batch",
                    BatchResult(
                        items=[],
                        elapsed=0.0,
                    ),
                )
            )
            return
        events.put(("batch", batch))

    def start() -> None:
        if not inputs:
            messagebox.showwarning("ebook2pdf", "Add at least one input book.")
            return
        output_dir = Path(output_dir_var.get()) if output_dir_var.get() else None
        style_value = style_var.get()
        style = None if style_value == "auto" else Style(style_value)
        attachments = attachments_var.get()
        verify = verify_var.get()
        agent_prompt = agent_prompt_text.get("1.0", "end").strip()
        agent = agent_var.get() or bool(agent_prompt)
        engine = Engine.LLM if llm_var.get() else Engine.DETERMINISTIC
        if agent_prompt and not agent_var.get():
            append("Agent guidance supplied; enabling the repair agent.")
        append(
            f"Starting batch of {len(inputs)} book(s); output: {output_dir or 'beside each input'}"
        )
        threading.Thread(
            target=worker,
            args=(
                list(inputs),
                output_dir,
                style,
                attachments,
                verify,
                engine,
                agent,
                agent_prompt,
            ),
            daemon=True,
        ).start()

    # Layout: every widget below is a child of `frame` and uses grid.
    tip(
        ttk.Label(frame, text="Input books"), "Books and HTML directories queued for conversion"
    ).grid(row=0, column=0, sticky="nw")
    list_frame = ttk.Frame(frame)
    tip(list_frame, "Queued books. Select several to remove them.")
    list_frame.grid(row=0, column=1, rowspan=3, sticky="nsew", padx=(8, 8))
    listbox = tip(
        tk.Listbox(list_frame, selectmode=tk.EXTENDED, height=8),
        "Queued books. Select several to remove them.",
    )
    scrollbar = tip(
        ttk.Scrollbar(list_frame, orient="vertical", command=listbox.yview),
        "Scroll the input list",
    )
    listbox.configure(yscrollcommand=scrollbar.set)
    listbox.pack(side="left", fill="both", expand=True)
    scrollbar.pack(side="right", fill="y")

    tip(
        ttk.Button(frame, text="Add files…", command=add_files),
        "Choose one or more EPUB/MOBI/PDF/HTML/Markdown files",
    ).grid(row=0, column=2, sticky="ew")
    tip(
        ttk.Button(frame, text="Add folder…", command=add_folder),
        "Add an HTML directory or a folder of book sources",
    ).grid(row=1, column=2, sticky="ew")
    tip(
        ttk.Button(frame, text="Remove selected", command=remove_selected),
        "Remove the selected entries from the queue",
    ).grid(row=2, column=2, sticky="ew")
    tip(
        ttk.Button(frame, text="Clear", command=clear_inputs),
        "Remove every book from the queue",
    ).grid(row=3, column=2, sticky="ew")

    tip(ttk.Label(frame, text="Output folder"), "Optional directory for generated PDFs").grid(
        row=4, column=0, sticky="w", pady=(10, 0)
    )
    output_entry = tip(
        ttk.Entry(frame, textvariable=output_dir_var),
        "Optional output directory. Leave blank to write each PDF beside its source.",
    )
    output_entry.grid(row=4, column=1, sticky="ew", pady=(10, 0), padx=(8, 8))
    tip(
        ttk.Button(frame, text="Browse…", command=choose_output_dir),
        "Choose the output directory",
    ).grid(row=4, column=2, sticky="ew", pady=(10, 0))

    tip(ttk.Label(frame, text="Style"), "Layout template used for generated PDFs").grid(
        row=5, column=0, sticky="w"
    )
    style_combo = tip(
        ttk.Combobox(
            frame,
            textvariable=style_var,
            values=["auto", *[style.value for style in Style]],
            state="readonly",
            width=18,
        ),
        "auto detects the publisher and falls back to Manning; choose a name to override it",
    )
    style_combo.grid(row=5, column=1, sticky="w", padx=(8, 8))

    tip(
        ttk.Checkbutton(frame, text="Code attachments", variable=attachments_var),
        "Embed every code block as a saveable file plus a ZIP index",
    ).grid(row=6, column=1, sticky="w", padx=(8, 8))
    tip(
        ttk.Checkbutton(frame, text="Verify margins", variable=verify_var),
        "Check text, images and drawings against page margins",
    ).grid(row=6, column=2, sticky="e")
    tip(
        ttk.Checkbutton(frame, text="Use LLM title pass", variable=llm_var),
        "Use a model for suspicious chapter titles and headings",
    ).grid(row=7, column=1, sticky="w", padx=(8, 8))
    tip(
        ttk.Checkbutton(frame, text="Use repair agent", variable=agent_var),
        "Use the skill-guided repair agent for headings, code and layout",
    ).grid(row=7, column=2, sticky="e")
    tip(
        ttk.Label(frame, text="Agent guidance / feedback"),
        "Optional corrections or guidance for the repair agent",
    ).grid(row=8, column=0, sticky="nw", pady=(10, 0))
    agent_prompt_text.grid(row=8, column=1, columnspan=2, sticky="ew", pady=(10, 0), padx=(8, 0))
    tip(
        ttk.Button(frame, text="Convert all", command=start),
        "Convert every queued book sequentially; disabled while a batch runs",
    ).grid(row=9, column=2, sticky="e", pady=(10, 0))

    log.grid(row=10, column=0, columnspan=3, sticky="nsew", pady=(12, 0))
    frame.rowconfigure(10, weight=1)
    frame.rowconfigure(0, weight=1)
    frame.columnconfigure(1, weight=1)

    append(
        "Add multiple books, choose an optional output folder, then Convert all. "
        "Each book is converted sequentially."
    )
    refresh_inputs()
    root.after(100, poll)
    root.mainloop()
