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
from .ingest import detect_source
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
    title: str,
    author: str,
    cover: Path | None,
    llm: bool,
    agent: bool,
    agent_prompt: str = "",
    agent_prompt_file: Path | None = None,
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
    )

    progress = _stage_report(quiet)

    if not multiple:
        source = sources[0]
        target = output
        if target is None and output_dir is not None:
            target = output_dir / output_for(source, None).name
        try:
            result = convert(source, target, options, progress=progress)
        except Ebook2PDFError as exc:
            _fail(str(exc))
        console.print(f"[bold green]PDF written:[/bold green] {result.pdf}")
        style_note = " (auto-detected)" if result.style_auto else ""
        console.print(
            f"  style: {result.style.value}{style_note} · {result.render.pages} pages · "
            f"{result.render.toc_entries} ToC entries · "
            f"{len(result.render.code_blocks)} code blocks · {result.elapsed:.1f}s"
        )
        if result.style_auto:
            console.print(f"  [dim]override: --style {STYLE_NAMES}[/dim]")
        if result.workdir.exists() and (keep_work or work_dir):
            console.print(f"  work directory: {result.workdir}")
        for warning in result.warnings:
            console.print(f"  [yellow]warning:[/yellow] {warning}")
        if result.render.verification is not None:
            console.print(result.render.verification.summary())
        return

    def on_start(index: int, total: int, source: str) -> None:
        console.print(f"\n[bold]({index}/{total})[/bold] {source}")

    def on_finish(item: BatchItem) -> None:
        if item.ok and item.result is not None:
            console.print(
                f"  [green]OK[/green] {item.output} "
                f"(style={item.result.style.value}"
                f"{' auto' if item.result.style_auto else ''}, "
                f"{item.result.render.pages} pages, {item.elapsed:.1f}s)"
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
        pages = str(item.result.render.pages) if item.result else "-"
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
        None, "--output", "-o", help="Destination PDF (single input only)."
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
    force: bool = typer.Option(False, "--force", "-f", help="Overwrite existing PDFs."),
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
) -> None:
    """Convert one or many books to PDF.

    Batch mode converts each input sequentially.  Without --output-dir, each
    PDF is written beside its source; with --output-dir, all PDFs are written
    there.  --output, --title, --author, --cover and --work-dir are
    single-book options.

    Each stage (ingest, style, HTML build, layout, PDF write, attachments,
    verification) prints a progress line with its duration; --quiet
    suppresses those lines.

    Examples:
      ebook2pdf convert novel.epub
      ebook2pdf convert a.epub b.epub c.mobi -O out/
      ebook2pdf convert ./books/*.epub -O out/ --fail-fast
      ebook2pdf convert book.epub -o book.pdf --style oreilly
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
    """List supported input extensions and which engine handles them."""
    table = Table(title="Supported inputs")
    table.add_column("Extension")
    table.add_column("Description")
    for extension, description in formats().items():
        table.add_row(f".{extension}", description)
    console.print(table)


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
def gui_command(
    backend: str = typer.Option(
        "auto",
        "--backend",
        "-b",
        help="GUI backend: auto (Qt if installed, else Tk), qt, or tk.",
    ),
) -> None:
    """Launch the GUI (PySide6 preferred, Tk fallback)."""
    from .gui import launch_gui

    try:
        launch_gui(backend)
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
