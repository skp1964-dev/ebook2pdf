"""Minimal Tk GUI over the same pipeline used by the CLI."""

from __future__ import annotations

import queue
import threading
from pathlib import Path

from .config import Engine, Style
from .pipeline import ConvertOptions, convert


def launch_gui() -> None:
    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox, ttk
    except ImportError as exc:  # pragma: no cover - platform dependent
        raise RuntimeError(
            "Tk is not available. Install python3-tk to use the GUI, or use the CLI."
        ) from exc

    root = tk.Tk()
    root.title("ebook2pdf")
    root.geometry("820x560")

    input_var = tk.StringVar()
    output_var = tk.StringVar()
    style_var = tk.StringVar(value="manning")
    attachments_var = tk.BooleanVar(value=False)
    verify_var = tk.BooleanVar(value=True)
    llm_var = tk.BooleanVar(value=False)
    agent_var = tk.BooleanVar(value=False)
    events: queue.Queue[tuple[str, object]] = queue.Queue()

    frame = ttk.Frame(root, padding=12)
    frame.pack(fill="both", expand=True)
    log = tk.Text(frame, height=18, wrap="word")
    log.configure(state="disabled")

    def append(message: str) -> None:
        """Queue a log update; the main-thread poll drains it."""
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
            elif kind == "success":
                finish(payload)
            elif kind == "error":
                fail(payload)
        root.after(100, poll)

    def choose_input() -> None:
        name = filedialog.askopenfilename(
            title="Choose an ebook or HTML/Markdown file",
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
        if name:
            input_var.set(name)
            if not output_var.get():
                output_var.set(str(Path(name).with_suffix(".pdf")))

    def choose_output() -> None:
        name = filedialog.asksaveasfilename(
            title="Save PDF as",
            defaultextension=".pdf",
            filetypes=[("PDF", "*.pdf")],
        )
        if name:
            output_var.set(name)

    def finish(result) -> None:
        append(f"Done: {result.pdf}")
        append(
            f"{result.render.pages} pages, {result.render.toc_entries} ToC entries, "
            f"{len(result.render.code_blocks)} code blocks, {result.elapsed:.1f}s"
        )
        for warning in result.warnings:
            append(f"warning: {warning}")
        if result.render.verification is not None:
            append(result.render.verification.summary())
        messagebox.showinfo("ebook2pdf", f"PDF written:\n{result.pdf}")

    def fail(exc: object) -> None:
        append(f"ERROR: {exc}")
        messagebox.showerror("ebook2pdf", str(exc))

    def worker(
        source: Path,
        output: Path,
        style: Style,
        attachments: bool,
        verify: bool,
        engine: Engine,
        agent: bool,
    ) -> None:
        try:
            result = convert(
                source,
                output,
                ConvertOptions(
                    style=style,
                    attachments=attachments,
                    verify=verify,
                    engine=engine,
                    agent=agent,
                    force=True,
                ),
            )
        except Exception as exc:  # noqa: BLE001 - report to the GUI
            events.put(("error", exc))
            return
        events.put(("success", result))

    def start() -> None:
        if not input_var.get() or not output_var.get():
            messagebox.showwarning("ebook2pdf", "Choose an input and an output file.")
            return
        # Read Tk variables on the main thread before starting the worker.
        source = Path(input_var.get())
        output = Path(output_var.get())
        style = Style(style_var.get())
        attachments = attachments_var.get()
        verify = verify_var.get()
        agent = agent_var.get()
        engine = Engine.LLM if llm_var.get() else Engine.DETERMINISTIC
        append(f"Converting {source} …")
        threading.Thread(
            target=worker,
            args=(source, output, style, attachments, verify, engine, agent),
            daemon=True,
        ).start()

    ttk.Label(frame, text="Input").grid(row=0, column=0, sticky="w")
    ttk.Entry(frame, textvariable=input_var, width=78).grid(row=0, column=1, sticky="ew")
    ttk.Button(frame, text="Browse…", command=choose_input).grid(row=0, column=2)

    ttk.Label(frame, text="Output").grid(row=1, column=0, sticky="w")
    ttk.Entry(frame, textvariable=output_var, width=78).grid(row=1, column=1, sticky="ew")
    ttk.Button(frame, text="Browse…", command=choose_output).grid(row=1, column=2)

    ttk.Label(frame, text="Style").grid(row=2, column=0, sticky="w")
    ttk.Combobox(
        frame,
        textvariable=style_var,
        values=["manning", "oreilly"],
        state="readonly",
        width=18,
    ).grid(row=2, column=1, sticky="w")

    ttk.Checkbutton(frame, text="Code attachments", variable=attachments_var).grid(
        row=3, column=1, sticky="w"
    )
    ttk.Checkbutton(frame, text="Verify margins", variable=verify_var).grid(
        row=3, column=2, sticky="e"
    )
    ttk.Checkbutton(frame, text="Use LLM title pass", variable=llm_var).grid(
        row=4, column=1, sticky="w"
    )
    ttk.Checkbutton(
        frame,
        text="Use repair agent (skill-guided)",
        variable=agent_var,
    ).grid(row=4, column=2, sticky="e")
    ttk.Button(frame, text="Convert", command=start).grid(row=5, column=2, sticky="e", pady=(8, 0))

    log.grid(row=6, column=0, columnspan=3, sticky="nsew", pady=(12, 0))
    frame.rowconfigure(6, weight=1)
    frame.columnconfigure(1, weight=1)
    append(
        "Deterministic conversion by default. LLM/agent passes are optional "
        "and only repair ambiguous structure."
    )
    root.after(100, poll)
    root.mainloop()
