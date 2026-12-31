"""ebook2pdf command line interface.

Run ``ebook2pdf --help`` for the command list, and
``ebook2pdf <command> --help`` for examples.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import click
import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from . import __version__
from .config import STYLE_NAMES, PageSize, Style
from .diagnostics import checks, formats, style_summary, version_info
from .errors import Ebook2PDFError
from .exporters import OutputFormat, format_aliases, format_extensions, parse_output_format
from .fetch import fetch_target_path, fetch_to_output
from .ingest import detect_source
from .learning import JournalError, add_entry, export_lessons, journal_path, list_entries
from .pipeline import BatchItem, ConvertOptions, convert, convert_many, inspect_source, output_for
from .progress import ProgressCallback, ProgressEvent
from .roundtrip import check_roundtrip
from .verify import Margins, verify_pdf

console = Console()
HELP_CONTEXT = {"help_option_names": ["-h", "--help"]}
app = typer.Typer(
    name="ebook2pdf",
    add_completion=False,
    rich_markup_mode="rich",
    no_args_is_help=True,
    context_settings=HELP_CONTEXT,
    help=(
        "Convert ebooks of most formats into cleaned-up, well-formatted PDFs.\n\n"
        "By default the layout is detected from publisher metadata; use --style "
        "manning, oreilly, packt, bpb or rheinwerk to override it.\n\n"
        "Examples:\n"
        "  [bold]ebook2pdf convert book.epub[/bold]\n"
        "  [bold]ebook2pdf fetch https://docs.example.com/guide/[/bold]\n"
        "  [bold]ebook2pdf convert book.epub -o book.pdf --style packt --attachments[/bold]\n"
        "  [bold]ebook2pdf inspect book.mobi[/bold]\n"
        "  [bold]ebook2pdf roundtrip book.epub --min-text 0.97[/bold]\n"
        "  [bold]ebook2pdf doctor[/bold]\n\n"
        "Environment:\n"
        "  No LLM setup is required: ebook2pdf probes local servers (Basalt :18080,\n"
        "  Strata :8090, Ollama :11434) and uses the model they serve.\n"
        "  EBOOK2PDF_API_URL, EBOOK2PDF_API_MODEL and EBOOK2PDF_API_KEY are\n"
        "  optional overrides."
    ),
)
journal_app = typer.Typer(no_args_is_help=True, context_settings=HELP_CONTEXT)
app.add_typer(
    journal_app,
    name="journal",
    help="Review, record and export sanitized, verified lessons stored locally.",
)


def _show_version(value: bool) -> None:
    if value:
        console.print(f"ebook2pdf {__version__}")
        raise typer.Exit()


@app.callback()
def _main(
    version: bool = typer.Option(
        False,
        "-v",
        "--version",
        help="Show the version and exit.",
        callback=_show_version,
        is_eager=True,
    ),
) -> None:
    """Top-level options; run a subcommand to convert."""


def _fail(message: str, code: int = 1) -> None:
    console.print(Panel.fit(message, title="ebook2pdf error", border_style="red"))
    raise typer.Exit(code)


def _style(value: str) -> Style | None:
    if value.strip().lower() in {"", "auto"}:
        return None
    try:
        return Style(value.lower())
    except ValueError:
        names = ", ".join(style.value for style in Style)
        raise typer.BadParameter(f"style must be one of: auto, {names}") from None


def _page_size(value: str) -> PageSize:
    for item in PageSize:
        if item.value.lower() == value.lower():
            return item
    raise typer.BadParameter("page size must be A4, Letter or Legal")


def _stage_report(quiet: bool) -> ProgressCallback | None:
    """Build the callback that prints per-stage progress lines."""
    if quiet:
        return None

    def report(event: ProgressEvent) -> None:
        detail = f" {event.detail}" if event.detail else ""
        if event.started:
            console.print(f"  [dim]{event.stage}{detail}…[/dim]")
        else:
            console.print(
                f"  [bold cyan]{event.stage}[/bold cyan]{detail} [dim]({event.elapsed:.1f}s)[/dim]"
            )

    return report


def _run_conversion(
    sources: list[str],
    *,
    output: Path | None,
    output_dir: Path | None,
    style: str,
    page_size: str,
    toc_depth: int,
    attachments: bool,
    verify: bool,
    strict: bool,
    keep_work: bool,
    work_dir: Path | None,
    force: bool,
    output_format: str | None,
    title: str,
    author: str,
    cover: Path | None,
    llm: bool,
    agent: bool,
    agent_prompt: str = "",
    agent_prompt_file: Path | None = None,
    llm_api_url: str = "",
    llm_api_key: str = "",
    llm_model: str = "",
    ollama_url: str = "",
    fail_fast: bool = False,
    quiet: bool = False,
) -> None:
    if not sources:
        _fail("At least one input is required.")
    multiple = len(sources) > 1
    if output is not None and output_dir is not None:
        _fail("Use either --output or --output-dir, not both.")
    if multiple and output is not None:
        _fail("--output is for one book; use --output-dir for batch conversion.")
    if multiple and (title or author or cover or work_dir):
        _fail(
            "--title, --author, --cover and --work-dir apply to one book. "
            "Use batch mode without those overrides, or convert each book separately."
        )

    prompt = agent_prompt.strip()
    if agent_prompt_file is not None:
        if not agent_prompt_file.exists():
            _fail(f"Agent prompt file not found: {agent_prompt_file}")
        try:
            file_prompt = agent_prompt_file.read_text(encoding="utf-8").strip()
        except OSError as exc:
            _fail(f"Could not read agent prompt file: {exc}")
        prompt = "\n\n".join(part for part in (prompt, file_prompt) if part)
    if prompt:
        agent = True

    try:
        resolved_output_format = parse_output_format(output_format)
    except Ebook2PDFError as exc:
        _fail(str(exc))
    options = ConvertOptions(
        style=_style(style),
        page_size=_page_size(page_size),
        toc_depth=toc_depth,
        attachments=attachments,
        verify=verify,
        strict=strict,
        keep_work=keep_work,
        work_dir=work_dir,
        force=force,
        title=title,
        author=author,
        cover=cover,
        llm=llm,
        agent=agent,
        agent_prompt=prompt,
        llm_api_url=llm_api_url,
        llm_api_key=llm_api_key,
        llm_model=llm_model,
        ollama_url=ollama_url,
        output_format=resolved_output_format,
    )

    progress = _stage_report(quiet)

    if not multiple:
        source = sources[0]
        target = output
        if target is None and output_dir is not None:
            target = output_dir / output_for(source, None, options.output_format).name
        try:
            result = convert(source, target, options, progress=progress)
        except Ebook2PDFError as exc:
            _fail(str(exc))
        if result.render is not None:
            console.print(f"[bold green]PDF written:[/bold green] {result.output}")
            style_note = " (auto-detected)" if result.style_auto else ""
            console.print(
                f"  style: {result.style.value}{style_note} · {result.render.pages} pages · "
                f"{result.render.toc_entries} ToC entries · "
                f"{len(result.render.code_blocks)} code blocks · {result.elapsed:.1f}s"
            )
            if result.style_auto:
                console.print(f"  [dim]override: --style {STYLE_NAMES}[/dim]")
        else:
            console.print(
                f"[bold green]{result.output_format.value.upper()} written:[/bold green] "
                f"{result.output} ({len(result.book.chapters)} chapters, {result.elapsed:.1f}s)"
            )
        if result.workdir.exists() and (keep_work or work_dir):
            console.print(f"  work directory: {result.workdir}")
        for warning in result.warnings:
            console.print(f"  [yellow]warning:[/yellow] {warning}")
        if result.render is not None and result.render.verification is not None:
            console.print(result.render.verification.summary())
        return

    def on_start(index: int, total: int, source: str) -> None:
        console.print(f"\n[bold]({index}/{total})[/bold] {source}")

    def on_finish(item: BatchItem) -> None:
        if item.ok and item.result is not None:
            detail = (
                f"{item.result.render.pages} pages"
                if item.result.render is not None
                else f"{len(item.result.book.chapters)} chapters"
            )
            console.print(
                f"  [green]OK[/green] {item.output} "
                f"(style={item.result.style.value}"
                f"{' auto' if item.result.style_auto else ''}, "
                f"{detail}, {item.elapsed:.1f}s)"
            )
            for warning in item.result.warnings:
                console.print(f"  [yellow]warning:[/yellow] {warning}")
        else:
            console.print(f"  [red]FAIL[/red] {item.source}: {item.error}")

    batch = convert_many(
        sources,
        options,
        output_dir=output_dir,
        fail_fast=fail_fast,
        on_start=on_start,
        on_finish=on_finish,
        progress=progress,
    )
    table = Table(title="Batch summary")
    table.add_column("#", justify="right")
    table.add_column("Source")
    table.add_column("Result")
    table.add_column("Pages", justify="right")
    table.add_column("Time", justify="right")
    for index, item in enumerate(batch.items, start=1):
        pages = (
            str(item.result.render.pages)
            if item.result is not None and item.result.render is not None
            else "-"
        )
        status = "OK" if item.ok else f"FAIL: {item.error[:80]}"
        table.add_row(str(index), item.source, status, pages, f"{item.elapsed:.1f}s")
    console.print(table)
    console.print(
        f"Batch: {len(batch.successes)}/{len(batch.items)} succeeded in {batch.elapsed:.1f}s"
    )
    if batch.failures:
        raise typer.Exit(1)


def _command(*args, **kwargs):
    """Register a command that accepts -h as well as --help."""
    kwargs.setdefault("context_settings", HELP_CONTEXT)
    return app.command(*args, **kwargs)


@_command("convert")
def convert_command(
    sources: list[str] = typer.Argument(
        ..., help="One or more inputs: files, HTML directories, or http(s) URLs."
    ),
    output: Path | None = typer.Option(
        None,
        "--output",
        "-o",
        help="Destination file (single input only); format follows its suffix or --format.",
    ),
    output_dir: Path | None = typer.Option(
        None,
        "--output-dir",
        "-O",
        help="Directory for batch outputs (or a single input to a named file there).",
    ),
    fail_fast: bool = typer.Option(
        False, "--fail-fast", help="Stop batch conversion at the first failure."
    ),
    quiet: bool = typer.Option(
        False,
        "--quiet",
        "-q",
        help="Suppress per-stage progress lines; results and warnings still print.",
    ),
    output_format: str | None = typer.Option(
        None,
        "--format",
        "--output-format",
        help=(
            "Final output: pdf (default), epub, html, odt, typst, latex or docx. "
            "Also inferred from -o suffix."
        ),
    ),
    style: str = typer.Option(
        "auto",
        "--style",
        "-s",
        help=f"auto (default), {STYLE_NAMES}.",
    ),
    page_size: str = typer.Option("A4", "--page-size", help="A4, Letter or Legal."),
    toc_depth: int = typer.Option(2, "--toc-depth", min=1, max=3, help="Contents depth (1-3)."),
    attachments: bool = typer.Option(
        False,
        "--attachments/--no-attachments",
        help="Embed every code block as a saveable file plus a ZIP.",
    ),
    verify: bool = typer.Option(True, "--verify/--no-verify", help="Check text/media margins."),
    strict: bool = typer.Option(False, "--strict", help="Fail on any verification issue."),
    keep_work: bool = typer.Option(False, "--keep-work", help="Keep the intermediate HTML/assets."),
    work_dir: Path | None = typer.Option(
        None, "--work-dir", help="Explicit intermediate directory (single input only)."
    ),
    force: bool = typer.Option(False, "--force", "-f", help="Overwrite an existing output file."),
    title: str = typer.Option("", "--title", help="Override the title (single input only)."),
    author: str = typer.Option("", "--author", help="Override the author (single input only)."),
    cover: Path | None = typer.Option(None, "--cover", help="Explicit cover (single input only)."),
    llm: bool = typer.Option(
        False,
        "--llm/--no-llm",
        help="Use an available OpenAI-compatible or Ollama model to repair suspicious titles.",
    ),
    agent: bool = typer.Option(
        False,
        "--agent/--no-agent",
        help="Use the ebook2pdf repair agent (loads the ebook2pdf skill; implies --llm).",
    ),
    agent_prompt: str = typer.Option(
        "",
        "--agent-prompt",
        help="Extra guidance/feedback for the repair agent; implies --agent.",
    ),
    agent_prompt_file: Path | None = typer.Option(
        None,
        "--agent-prompt-file",
        help="Read extra agent guidance/feedback from a file; implies --agent.",
    ),
    llm_api_url: str = typer.Option(
        "",
        "--llm-api-url",
        help="LLM API endpoint URL (overrides server probing; env: EBOOK2PDF_API_URL).",
    ),
    llm_api_key: str = typer.Option(
        "",
        "--llm-api-key",
        help="LLM API bearer key (env: EBOOK2PDF_API_KEY).",
    ),
    llm_model: str = typer.Option(
        "",
        "--llm-model",
        help="LLM model name (defaults to server's first model; env: EBOOK2PDF_API_MODEL).",
    ),
    ollama_url: str = typer.Option(
        "",
        "--ollama-url",
        help="Ollama base URL (env: EBOOK2PDF_OLLAMA_URL).",
    ),
) -> None:
    """Convert one or many books to PDF or an editable output format.

     Batch mode converts each input sequentially.  Without --output-dir, each
     selected output is written beside its source; with --output-dir, outputs
     are written there.  --output, --title, --author, --cover and --work-dir are
     single-book options.

     Each stage prints a progress line with its duration; --quiet
     suppresses those lines.

     Examples:
       ebook2pdf convert novel.epub
       ebook2pdf convert a.epub b.epub c.mobi -O out/
       ebook2pdf convert ./books/*.epub -O out/ --fail-fast
       ebook2pdf convert book.epub -o book.pdf --style oreilly
       ebook2pdf convert book.epub --format docx -o book.docx
       ebook2pdf convert book.epub --format docx -o book.docx
    ebook2pdf convert book.epub --format latex -o book.tex
       ebook2pdf convert book.epub --attachments --keep-work
    """
    _run_conversion(
        sources,
        output=output,
        output_dir=output_dir,
        style=style,
        page_size=page_size,
        toc_depth=toc_depth,
        attachments=attachments,
        verify=verify,
        strict=strict,
        keep_work=keep_work,
        work_dir=work_dir,
        force=force,
        output_format=output_format,
        title=title,
        author=author,
        cover=cover,
        llm=llm,
        agent=agent,
        agent_prompt=agent_prompt,
        agent_prompt_file=agent_prompt_file,
        fail_fast=fail_fast,
        quiet=quiet,
    )


def _fetch_default_target(url: str, fmt: str) -> Path:
    return fetch_target_path(url, fmt)


@_command("fetch")
def fetch_command(
    url: str = typer.Argument(..., help="Web page, docs site, or online book URL to download."),
    output: Path | None = typer.Option(
        None, "--output", "-o", help="Destination file (default: derived from the URL)."
    ),
    fmt: str = typer.Option(
        "pdf",
        "--format",
        "-f",
        help="Output format: pdf (default), epub, html, odt, typst, latex or docx.",
    ),
    max_pages: int = typer.Option(
        80, "--max-pages", min=1, help="Cap on pages walked from a docs site."
    ),
    depth: int = typer.Option(4, "--depth", min=0, help="Link-walk depth below the start page."),
    delay: float = typer.Option(
        0.5, "--delay", min=0.0, help="Base seconds between requests to one host."
    ),
    title: str = typer.Option("", "--title", help="Override the book title."),
    author: str = typer.Option("", "--author", help="Override the book author."),
    llm: bool = typer.Option(
        False,
        "--llm/--no-llm",
        help="Use an available model to repair suspicious titles (PDF format).",
    ),
    llm_api_url: str = typer.Option(
        "",
        "--llm-api-url",
        help="LLM API endpoint URL (env: EBOOK2PDF_API_URL).",
    ),
    llm_api_key: str = typer.Option(
        "",
        "--llm-api-key",
        help="LLM API bearer key (env: EBOOK2PDF_API_KEY).",
    ),
    llm_model: str = typer.Option(
        "",
        "--llm-model",
        help="LLM model name (env: EBOOK2PDF_API_MODEL).",
    ),
    ollama_url: str = typer.Option(
        "",
        "--ollama-url",
        help="Ollama base URL (env: EBOOK2PDF_OLLAMA_URL).",
    ),
    ignore_robots: bool = typer.Option(
        False, "--ignore-robots", help="Do not consult robots.txt (use with care)."
    ),
    aggressive: bool = typer.Option(
        False,
        "--aggressive",
        help=(
            "Broaden bounded link discovery and use an available LLM to rank links "
            "(robots-compliant)."
        ),
    ),
    force: bool = typer.Option(False, "--force", help="Overwrite the destination if it exists."),
    quiet: bool = typer.Option(False, "--quiet", "-q", help="Suppress per-stage progress lines."),
) -> None:
    """Download a web document -- page, docs site or online book -- to a file.

    A single URL becomes a one-chapter book.  A docs site is walked
    breadth-first (respecting robots.txt and the site's crawl-delay), using
    the framework's declared reading order when it declares one. PDF, EPUB,
    HTML, ODT, Typst, LaTeX and DOCX use the same final-output writers as convert.
    ``--aggressive`` opts into broader discovery and LLM link ranking; it is
    still same-site, capped, normally paced and always honors robots.txt.

    Examples:
      ebook2pdf fetch https://docs.example.com/guide/
      ebook2pdf fetch https://example.com/article.html -f epub
      ebook2pdf fetch https://docs.example.com/ -o book.pdf --max-pages 40
      ebook2pdf fetch https://example.com/post --depth 1 --title "My Post"
      ebook2pdf fetch https://docs.example.com/ --aggressive --max-pages 120
    """
    output_format = parse_output_format(fmt)
    if output_format is None:
        raise typer.BadParameter("format must be pdf, epub, html, odt, typst, latex or docx")
    if aggressive and ignore_robots:
        raise typer.BadParameter("--aggressive always honors robots.txt; remove --ignore-robots")
    target = output or _fetch_default_target(url, output_format.value)
    if target.exists() and not force:
        _fail(f"Output already exists: {target} (pass --force to overwrite)")
    on_progress = _stage_report(quiet)
    try:
        result = fetch_to_output(
            url,
            target,
            output_format,
            options=ConvertOptions(
                style=_style("auto"),
                llm=llm,
                force=force,
                llm_api_url=llm_api_url,
                llm_api_key=llm_api_key,
                llm_model=llm_model,
                ollama_url=ollama_url,
            ),
            title=title or None,
            author=author or None,
            max_pages=max_pages,
            depth=depth,
            delay=delay,
            follow_robots=not ignore_robots,
            aggressive=aggressive,
            on_progress=on_progress,
        )
        details = f"{result.chapters} chapters"
        if result.pages is not None:
            details += f", {result.pages} pages"
        console.print(f"[bold green]Wrote[/bold green] {result.output} ({details})")
    except Ebook2PDFError as exc:
        _fail(str(exc))


@journal_app.command("add")
def journal_add_command(
    category: str = typer.Option(
        ..., "--category", help="Short area, e.g. fetch, layout or packaging."
    ),
    symptom: str = typer.Option(
        ..., "--symptom", help="Sanitized summary of the important failure."
    ),
    resolution: str = typer.Option(..., "--resolution", help="What fixed it."),
    lesson: str = typer.Option(..., "--lesson", help="Reusable advice for a future iteration."),
    verified: bool = typer.Option(
        False, "--verified", help="Allow this lesson in agent handoff exports."
    ),
) -> None:
    """Record a curated error, resolution and lesson in the local journal."""
    try:
        entry = add_entry(
            category=category,
            symptom=symptom,
            resolution=resolution,
            lesson=lesson,
            verified=verified,
        )
    except JournalError as exc:
        _fail(str(exc))
    console.print(f"Recorded {entry.id} in {journal_path()}")
    if not verified:
        console.print("Not marked verified; it will be omitted from lesson exports.")


@journal_app.command("list")
def journal_list_command(
    limit: int = typer.Option(
        25, "--limit", min=1, max=100, help="Maximum recent entries to show."
    ),
) -> None:
    """Review recent local journal entries."""
    try:
        entries = list_entries()[-limit:]
    except JournalError as exc:
        _fail(str(exc))
    table = Table(title=f"Learning journal — {journal_path()}")
    table.add_column("Date", style="dim")
    table.add_column("Category")
    table.add_column("Verified")
    table.add_column("Symptom")
    for entry in entries:
        table.add_row(
            entry.created_at[:10], entry.category, "yes" if entry.verified else "no", entry.symptom
        )
    if entries:
        console.print(table)
    else:
        console.print(
            f"No journal entries yet. Use [bold]ebook2pdf journal add[/bold]. ({journal_path()})"
        )


@journal_app.command("export")
def journal_export_command(
    output: Path = typer.Option(
        Path("ebook2pdf-lessons.md"), "--output", "-o", help="Markdown handoff file."
    ),
    force: bool = typer.Option(False, "--force", help="Overwrite the destination if it exists."),
) -> None:
    """Export only verified lessons as a sanitized Markdown handoff."""
    if output.exists() and not force:
        _fail(f"Output already exists: {output} (pass --force to overwrite)")
    try:
        count = export_lessons(output)
    except JournalError as exc:
        _fail(str(exc))
    console.print(f"Exported {count} verified lesson(s) to {output}")


@_command("inspect")
def inspect_command(
    source: str = typer.Argument(..., help="Input file, HTML directory, or URL."),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output."),
) -> None:
    """Show format, metadata, chapter list and extraction warnings without rendering."""
    try:
        kind = detect_source(source)
        book = inspect_source(source, cleanup=False)
    except Ebook2PDFError as exc:
        _fail(str(exc))
    try:
        payload = {
            "source": source,
            "kind": kind,
            "format": book.source_format,
            "title": book.title,
            "author": book.author,
            "language": book.language,
            "chapters": [
                {"label": chapter.label, "title": chapter.title, "chars": len(chapter.text())}
                for chapter in book.chapters
            ],
            "cover": str(book.cover_path) if book.cover_path else None,
            "warnings": book.warnings,
        }
        if as_json:
            console.print_json(json.dumps(payload))
            return
        console.print(f"[bold]{book.title}[/bold] — {book.author or 'unknown author'}")
        console.print(f"  detected: {kind} → {book.source_format}; {len(book.chapters)} chapters")
        if book.cover_path:
            console.print(f"  cover: {book.cover_path}")
        table = Table(title="Chapters", show_lines=False)
        table.add_column("#", justify="right")
        table.add_column("Label")
        table.add_column("Title")
        table.add_column("Chars", justify="right")
        for index, chapter in enumerate(book.chapters, start=1):
            table.add_row(str(index), chapter.label, chapter.title, str(len(chapter.text())))
        console.print(table)
        for warning in book.warnings:
            console.print(f"  [yellow]warning:[/yellow] {warning}")
    finally:
        if book.workdir is not None:
            shutil.rmtree(book.workdir, ignore_errors=True)


@_command("verify")
def verify_command(
    pdf: Path = typer.Argument(..., exists=True, dir_okay=False, help="Generated PDF."),
    top_cm: float = typer.Option(2.35, "--top-cm"),
    bottom_cm: float = typer.Option(2.35, "--bottom-cm"),
    left_cm: float = typer.Option(2.0, "--left-cm"),
    right_cm: float = typer.Option(2.0, "--right-cm"),
    strict_media: bool = typer.Option(True, "--strict-media/--no-strict-media"),
) -> None:
    """Check text, image and table geometry against the page margins."""
    result = verify_pdf(
        pdf,
        margins=Margins(top_cm, bottom_cm, left_cm, right_cm),
        strict_media=strict_media,
    )
    console.print(result.summary())
    if not result.ok:
        raise typer.Exit(1)


@_command("roundtrip")
def roundtrip_command(
    source: str = typer.Argument(..., help="Input book."),
    output: Path | None = typer.Option(None, "--output", "-o", help="Keep the test PDF here."),
    style: str = typer.Option(
        "auto",
        "--style",
        help=f"auto (default), {STYLE_NAMES}.",
    ),
    min_text: float = typer.Option(0.95, "--min-text", help="Required source-token coverage."),
    min_code: float = typer.Option(0.90, "--min-code", help="Required code-block coverage."),
    force: bool = typer.Option(True, "--force/--no-force"),
) -> None:
    """Convert, then compare source text/code with the text extracted from the PDF."""
    target = output or Path(str(source)).with_suffix(".roundtrip.pdf")
    try:
        result = convert(
            source,
            target,
            ConvertOptions(style=_style(style), verify=True, force=force),
        )
    except Ebook2PDFError as exc:
        _fail(str(exc))
    report = check_roundtrip(result.book, target)
    console.print(report.summary())
    if report.missing_tokens:
        console.print("  missing tokens: " + ", ".join(report.missing_tokens[:20]))
    if report.missing_code:
        console.print("  missing code blocks: " + ", ".join(report.missing_code))
    if report.text_coverage < min_text or report.code_coverage < min_code:
        _fail(
            f"Round-trip coverage below threshold: text {report.text_coverage:.1%} "
            f"(need {min_text:.0%}), code {report.code_coverage:.1%} (need {min_code:.0%})."
        )
    console.print(f"[green]round-trip OK[/green] — {target}")


@_command("formats")
def formats_command() -> None:
    """List supported input extensions and output formats."""
    table = Table(title="Supported inputs")
    table.add_column("Extension")
    table.add_column("Description")
    for extension, description in formats().items():
        table.add_row(f".{extension}", description)
    console.print(table)

    outputs = Table(title="Supported outputs")
    outputs.add_column("Format")
    outputs.add_column("Suffix")
    outputs.add_column("Also accepts")
    outputs.add_column("Notes")
    for fmt in sorted(OutputFormat, key=lambda item: item.value):
        suffix = fmt.suffix
        others = [ext for ext in format_extensions(fmt) if ext != suffix]
        notes = []
        if fmt is OutputFormat.PDF:
            notes.append("default")
        aliases = format_aliases(fmt)
        if aliases:
            notes.append("aliases: " + ", ".join(aliases))
        outputs.add_row(
            fmt.value,
            suffix,
            ", ".join(others) or "-",
            "; ".join(notes) or "-",
        )
    console.print(outputs)


@_command("styles")
def styles_command() -> None:
    """Describe the built-in page layouts."""
    table = Table(title="Styles")
    table.add_column("Name")
    table.add_column("Description")
    for name, description in style_summary().items():
        table.add_row(name, description)
    console.print(table)


@_command("doctor")
def doctor_command() -> None:
    """Check Python, libraries, Calibre, Pandoc, packaging tools and LLM availability."""
    table = Table(title=version_info())
    table.add_column("Check")
    table.add_column("Status")
    table.add_column("Detail")
    required_ok = True
    optional_names = {"Calibre ebook-convert", "Pandoc", "LLM model", "Debian packaging"}
    for check in checks():
        status = "[green]OK[/green]" if check.ok else "[yellow]missing[/yellow]"
        if not check.ok and check.name not in optional_names:
            required_ok = False
            status = "[red]FAIL[/red]"
        table.add_row(check.name, status, check.detail)
    console.print(table)
    if not required_ok:
        raise typer.Exit(1)


@_command("mcp")
def mcp_command() -> None:
    """Serve ebook2pdf's pipeline as MCP tools over stdio.

    Add the server to an MCP host (OpenCode, Claude Desktop, etc.) with:
      ebook2pdf mcp

    Requires the optional MCP extra:
      uv sync --extra mcp
    """
    try:
        from .mcp_server import run
    except ImportError:
        _fail("MCP support is not installed. Install the extra:\n  uv sync --extra mcp")
    run()


@_command("gui")
def gui_command() -> None:
    """Launch the PySide6 desktop GUI."""
    from .gui import launch_gui

    try:
        launch_gui()
    except Exception as exc:
        _fail(str(exc))


@_command("agent")
def agent_command(
    sources: list[str] = typer.Argument(
        ..., help="One or more inputs: files, HTML directories, or URLs."
    ),
    output: Path | None = typer.Option(
        None, "--output", "-o", help="Destination PDF (single input)."
    ),
    output_dir: Path | None = typer.Option(
        None, "--output-dir", "-O", help="Directory for batch outputs."
    ),
    fail_fast: bool = typer.Option(False, "--fail-fast"),
    quiet: bool = typer.Option(False, "--quiet", "-q", help="Suppress per-stage progress lines."),
    style: str = typer.Option(
        "auto",
        "--style",
        "-s",
        help=f"auto (default), {STYLE_NAMES}.",
    ),
    page_size: str = typer.Option("A4", "--page-size", help="A4, Letter or Legal."),
    toc_depth: int = typer.Option(2, "--toc-depth", min=1, max=3),
    attachments: bool = typer.Option(False, "--attachments/--no-attachments"),
    verify: bool = typer.Option(True, "--verify/--no-verify"),
    strict: bool = typer.Option(False, "--strict"),
    keep_work: bool = typer.Option(False, "--keep-work"),
    work_dir: Path | None = typer.Option(None, "--work-dir"),
    force: bool = typer.Option(False, "--force", "-f"),
    output_format: str | None = typer.Option(
        None,
        "--format",
        "--output-format",
        help="Final output: pdf (default), epub, html, odt, typst, latex or docx.",
    ),
    title: str = typer.Option("", "--title"),
    author: str = typer.Option("", "--author"),
    cover: Path | None = typer.Option(None, "--cover"),
    agent_prompt: str = typer.Option(
        "",
        "--agent-prompt",
        help="Extra guidance/feedback for the repair agent.",
    ),
    agent_prompt_file: Path | None = typer.Option(
        None,
        "--agent-prompt-file",
        help="Read extra agent guidance/feedback from a file.",
    ),
) -> None:
    """Convert one or many books using the ebook2pdf repair agent.

    The agent loads the ebook2pdf skill, inspects only ambiguous headings and
    code labels, returns JSON decisions, and leaves normal prose untouched.
    Batch mode runs each input sequentially.
    """
    _run_conversion(
        sources,
        output=output,
        output_dir=output_dir,
        style=style,
        page_size=page_size,
        toc_depth=toc_depth,
        attachments=attachments,
        verify=verify,
        strict=strict,
        keep_work=keep_work,
        work_dir=work_dir,
        force=force,
        output_format=output_format,
        title=title,
        author=author,
        cover=cover,
        llm=False,
        agent=True,
        agent_prompt=agent_prompt,
        agent_prompt_file=agent_prompt_file,
        fail_fast=fail_fast,
        quiet=quiet,
    )


@_command("help")
def help_command(
    ctx: typer.Context,
    topic: str | None = typer.Argument(
        None, help="Command to describe, e.g. convert or roundtrip."
    ),
) -> None:
    """Show the main help or the help for one command.

    Examples:
      ebook2pdf help
      ebook2pdf help convert
      ebook2pdf convert -h
    """
    root_ctx = ctx.find_root()
    root: Any = root_ctx.command
    if not topic:
        click.echo(root.get_help(root_ctx))
        return
    command = root.get_command(root_ctx, topic)
    if command is None:
        console.print(f"[red]Unknown command:[/red] {topic}")
        console.print("Run [bold]ebook2pdf help[/bold] for the command list.")
        raise typer.Exit(2)
    sub_ctx = click.Context(command, info_name=topic, parent=root_ctx)  # type: ignore[arg-type]
    click.echo(command.get_help(sub_ctx))


@_command("userguide")
def userguide_command(
    no_pager: bool = typer.Option(
        False, "--no-pager", help="Print the guide instead of using a pager."
    ),
) -> None:
    """Show the complete user guide, using $PAGER/less when available."""
    from importlib.resources import files

    try:
        guide = files("ebook2pdf").joinpath("USERGUIDE.md").read_text(encoding="utf-8")
    except (FileNotFoundError, ModuleNotFoundError):
        _fail("USERGUIDE.md is missing from this installation.")
    if no_pager or not sys.stdout.isatty():
        click.echo(guide)
        return
    pager = (os.environ.get("PAGER") or os.environ.get("BAT_PAGER") or "less").strip()
    if pager in ("", "cat"):
        click.echo(guide)
        return
    try:
        subprocess.run(
            shlex.split(pager),
            input=guide,
            text=True,
            check=False,
        )
    except (OSError, ValueError):
        click.echo(guide)


@_command("version")
def version_command() -> None:
    """Print the version and Python/platform details."""
    console.print(version_info())


def gui_shortcut() -> None:
    """Launch the GUI directly; equivalent to ``ebook2pdf gui``.

    Installed as the ``qEbook2pdf`` console script so the GUI can be started
    without remembering the subcommand.
    """
    app(args=["gui", *sys.argv[1:]])


def main() -> None:
    app()


if __name__ == "__main__":
    main()
