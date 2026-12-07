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

    root = tk.Tk()
    root.title("ebook2pdf")
    root.geometry("900x650")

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
    agent_prompt_text = tk.Text(frame, height=4, wrap="word")

    log = tk.Text(frame, height=16, wrap="word")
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
                on_finish=lambda item: append(
                    f"OK {item.output} (style={item.result.style.value}"
                    f"{' auto' if item.result.style_auto else ''}, "
                    f"{item.result.render.pages} pages, {item.elapsed:.1f}s)"
                    if item.ok and item.result is not None
                    else f"FAIL {item.source}: {item.error}"
                ),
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
    ttk.Label(frame, text="Input books").grid(row=0, column=0, sticky="nw")
    list_frame = ttk.Frame(frame)
    list_frame.grid(row=0, column=1, rowspan=3, sticky="nsew", padx=(8, 8))
    listbox = tk.Listbox(list_frame, selectmode=tk.EXTENDED, height=8)
    scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=listbox.yview)
    listbox.configure(yscrollcommand=scrollbar.set)
    listbox.pack(side="left", fill="both", expand=True)
    scrollbar.pack(side="right", fill="y")

    ttk.Button(frame, text="Add files…", command=add_files).grid(row=0, column=2, sticky="ew")
    ttk.Button(frame, text="Add folder…", command=add_folder).grid(row=1, column=2, sticky="ew")
    ttk.Button(frame, text="Remove selected", command=remove_selected).grid(
        row=2, column=2, sticky="ew"
    )
    ttk.Button(frame, text="Clear", command=clear_inputs).grid(row=3, column=2, sticky="ew")

    ttk.Label(frame, text="Output folder").grid(row=4, column=0, sticky="w", pady=(10, 0))
    ttk.Entry(frame, textvariable=output_dir_var).grid(
        row=4, column=1, sticky="ew", pady=(10, 0), padx=(8, 8)
    )
    ttk.Button(frame, text="Browse…", command=choose_output_dir).grid(
        row=4, column=2, sticky="ew", pady=(10, 0)
    )

    ttk.Label(frame, text="Style").grid(row=5, column=0, sticky="w")
    ttk.Combobox(
        frame,
        textvariable=style_var,
        values=["auto", *[style.value for style in Style]],
        state="readonly",
        width=18,
    ).grid(row=5, column=1, sticky="w", padx=(8, 8))

    ttk.Checkbutton(frame, text="Code attachments", variable=attachments_var).grid(
        row=6, column=1, sticky="w", padx=(8, 8)
    )
    ttk.Checkbutton(frame, text="Verify margins", variable=verify_var).grid(
        row=6, column=2, sticky="e"
    )
    ttk.Checkbutton(frame, text="Use LLM title pass", variable=llm_var).grid(
        row=7, column=1, sticky="w", padx=(8, 8)
    )
    ttk.Checkbutton(frame, text="Use repair agent", variable=agent_var).grid(
        row=7, column=2, sticky="e"
    )
    ttk.Label(frame, text="Agent guidance / feedback").grid(
        row=8, column=0, sticky="nw", pady=(10, 0)
    )
    agent_prompt_text.grid(row=8, column=1, columnspan=2, sticky="ew", pady=(10, 0), padx=(8, 0))
    ttk.Button(frame, text="Convert all", command=start).grid(
        row=9, column=2, sticky="e", pady=(10, 0)
    )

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
