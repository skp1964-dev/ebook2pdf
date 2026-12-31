"""MCP server exposing ebook2pdf's pipeline as agent tools.

Run with::

    ebook2pdf mcp

The server is intentionally a thin adapter over the same deterministic
pipeline and batch runner used by the CLI.  An MCP host (OpenCode, Claude,
etc.) owns the conversation and tool loop; ebook2pdf supplies the tools.
"""

from __future__ import annotations

import functools
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from .config import PageSize, Style
from .diagnostics import checks
from .diagnostics import formats as format_list
from .exporters import OutputFormat
from .ingest import detect_source
from .model import Book
from .pipeline import ConvertOptions, convert, convert_many, inspect_source
from .roundtrip import check_roundtrip
from .skill import load_skill_guide
from .verify import Margins
from .verify import verify_pdf as run_verify

mcp = MCPServer("ebook2pdf")


def _tool[F: Callable[..., Any]](fn: F) -> F:
    """Register a tool and surface expected failures with their message.

    Without this wrapper the MCP SDK reports only "Error executing tool X",
    which gives an agent nothing to correct.  ``ToolError`` keeps the detail
    while still marking the call as an error.
    """

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except ToolError:
            raise
        except Exception as exc:  # noqa: BLE001 - converted to a tool error
            message = str(exc).strip() or exc.__class__.__name__
            raise ToolError(message) from exc

    return cast(F, mcp.tool()(wrapper))


def _style(value: str) -> Style | None:
    if value.strip().lower() in {"", "auto"}:
        return None
    try:
        return Style(value.lower())
    except ValueError:
        names = ", ".join(style.value for style in Style)
        raise ValueError(f"style must be one of: auto, {names}") from None


def _page_size(value: str) -> PageSize:
    for item in PageSize:
        if item.value.lower() == value.lower():
            return item
    raise ValueError("page_size must be A4, Letter or Legal")


def _book_summary(book: Book) -> dict:
    return {
        "title": book.title,
        "author": book.author,
        "publisher": book.publisher,
        "language": book.language,
        "format": book.source_format,
        "chapters": [
            {
                "label": chapter.label,
                "title": chapter.title,
                "chars": len(chapter.text()),
            }
            for chapter in book.chapters
        ],
        "cover": str(book.cover_path) if book.cover_path else None,
        "warnings": list(book.warnings),
    }


def _result_summary(result) -> dict:
    verification = result.render.verification
    return {
        "ok": True,
        "style": result.style.value,
        "style_auto": result.style_auto,
        "pdf": str(result.pdf),
        "pages": result.render.pages,
        "toc_entries": result.render.toc_entries,
        "code_blocks": len(result.render.code_blocks),
        "elapsed": round(result.elapsed, 2),
        "warnings": list(result.warnings),
        "verification": (
            {
                "ok": verification.ok,
                "summary": verification.summary(),
                "media_outside": len(verification.media_out),
                "images_outside": verification.images_outside,
                "drawings_outside": verification.drawings_outside,
                "pages_with_media_outside": verification.media_pages[:20],
                "equation_labels_checked": len(verification.equation_labels),
                "equation_issues": len(verification.equation_issues),
            }
            if verification is not None
            else None
        ),
    }


@_tool
def list_formats() -> dict[str, Any]:
    """List supported input extensions and output formats."""
    return {
        "inputs": format_list(),
        "outputs": [fmt.value for fmt in sorted(OutputFormat, key=lambda item: item.value)],
    }


@_tool
def doctor() -> list[dict]:
    """Return environment, dependency, GUI, LLM and skill checks."""
    return [{"name": check.name, "ok": check.ok, "detail": check.detail} for check in checks()]


@_tool
def skill_info() -> dict:
    """Show which ebook2pdf skill guide the repair agent will load."""
    guide = load_skill_guide()
    return {
        "source": str(guide.source) if guide.source else None,
        "fallback": guide.fallback,
        "chars": len(guide.text),
    }


@_tool
def inspect_book(source: str) -> dict:
    """Inspect a book without rendering: format, metadata, chapters and warnings."""
    kind = detect_source(source)
    book = inspect_source(source, cleanup=False)
    try:
        summary = _book_summary(book)
    finally:
        if book.workdir is not None:
            shutil.rmtree(book.workdir, ignore_errors=True)
    summary["kind"] = kind
    return summary


@_tool
def read_chapter(source: str, chapter: int = 1, max_chars: int = 8000) -> dict:
    """Read one chapter's text so the agent can inspect the actual content.

    ``chapter`` is 1-based.  Text is truncated to max_chars (hard-capped at
    20000) to keep the agent context bounded.
    """
    max_chars = max(500, min(20000, max_chars))
    book = inspect_source(source, cleanup=False)
    try:
        if chapter < 1 or chapter > len(book.chapters):
            raise ValueError(f"chapter must be between 1 and {len(book.chapters)}")
        item = book.chapters[chapter - 1]
        text = item.text()
        return {
            "chapter": chapter,
            "label": item.label,
            "title": item.title,
            "text": text[:max_chars],
            "truncated": len(text) > max_chars,
            "chars": len(text),
        }
    finally:
        if book.workdir is not None:
            shutil.rmtree(book.workdir, ignore_errors=True)


@_tool
def convert_book(
    source: str,
    output: str | None = None,
    style: str = "auto",
    page_size: str = "A4",
    toc_depth: int = 2,
    attachments: bool = False,
    verify: bool = True,
    force: bool = False,
    agent: bool = False,
    agent_prompt: str = "",
) -> dict:
    """Convert one book to PDF and return page/code/verification details.

    Set agent=True (or provide agent_prompt) to use the skill-guided repair
    agent.  Set force=True to overwrite an existing output.
    """
    prompt = agent_prompt.strip()
    result = convert(
        source,
        Path(output) if output else None,
        ConvertOptions(
            style=_style(style),
            page_size=_page_size(page_size),
            toc_depth=max(1, min(3, toc_depth)),
            attachments=attachments,
            verify=verify,
            force=force,
            agent=agent or bool(prompt),
            agent_prompt=prompt,
        ),
    )
    summary = _result_summary(result)
    summary["book"] = _book_summary(result.book)
    return summary


@_tool
def convert_batch(
    sources: list[str],
    output_dir: str | None = None,
    style: str = "auto",
    page_size: str = "A4",
    toc_depth: int = 2,
    attachments: bool = False,
    verify: bool = True,
    force: bool = False,
    fail_fast: bool = False,
    agent: bool = False,
    agent_prompt: str = "",
) -> dict:
    """Convert several books sequentially and return per-book outcomes."""
    prompt = agent_prompt.strip()
    batch = convert_many(
        sources,
        ConvertOptions(
            style=_style(style),
            page_size=_page_size(page_size),
            toc_depth=max(1, min(3, toc_depth)),
            attachments=attachments,
            verify=verify,
            force=force,
            agent=agent or bool(prompt),
            agent_prompt=prompt,
        ),
        output_dir=Path(output_dir) if output_dir else None,
        fail_fast=fail_fast,
    )
    return {
        "ok": batch.ok,
        "succeeded": len(batch.successes),
        "failed": len(batch.failures),
        "elapsed": round(batch.elapsed, 2),
        "items": [
            {
                "source": item.source,
                "output": str(item.output) if item.output else None,
                "ok": item.ok,
                "error": item.error,
                "pages": (
                    item.result.render.pages
                    if item.result is not None and item.result.render is not None
                    else None
                ),
                "output_format": item.result.output_format.value if item.result else None,
                "style": item.result.style.value if item.result else None,
                "style_auto": item.result.style_auto if item.result else None,
                "elapsed": round(item.elapsed, 2),
            }
            for item in batch.items
        ],
    }


@_tool
def verify_pdf(
    pdf: str,
    top_cm: float = 2.35,
    bottom_cm: float = 2.35,
    left_cm: float = 2.0,
    right_cm: float = 2.0,
    strict_media: bool = True,
) -> dict:
    """Check a generated PDF against text/media margins."""
    result = run_verify(
        Path(pdf),
        margins=Margins(top_cm, bottom_cm, left_cm, right_cm),
        strict_media=strict_media,
    )
    return {
        "ok": result.ok,
        "pages": result.pages,
        "media_outside": len(result.media_out),
        "images_outside": result.images_outside,
        "drawings_outside": result.drawings_outside,
        "pages_with_media_outside": result.media_pages[:20],
        "equation_labels_checked": len(result.equation_labels),
        "equation_issues": len(result.equation_issues),
        "below_bottom": len(result.body_bottom),
        "beyond_right": len(result.beyond_right),
        "beyond_left": len(result.beyond_left),
        "toc_pages": result.toc_pages,
        "summary": result.summary(),
    }


@_tool
def roundtrip_book(
    source: str,
    output: str | None = None,
    style: str = "auto",
    min_text: float = 0.95,
    min_code: float = 0.90,
) -> dict:
    """Convert a book, compare source and PDF text, and report coverage."""
    with tempfile.TemporaryDirectory(prefix="ebook2pdf-mcp-") as tmp:
        target = Path(output) if output else Path(tmp) / "roundtrip.pdf"
        result = convert(
            source,
            target,
            ConvertOptions(style=_style(style), force=True, verify=True),
        )
        report = check_roundtrip(result.book, target)
        return {
            "ok": report.text_coverage >= min_text and report.code_coverage >= min_code,
            "pdf": str(target) if output else None,
            "style": result.style.value,
            "style_auto": result.style_auto,
            "text_coverage": round(report.text_coverage, 4),
            "code_coverage": round(report.code_coverage, 4),
            "missing_tokens": report.missing_tokens,
            "missing_code": report.missing_code,
            "summary": report.summary(),
        }


@mcp.resource("ebook2pdf://userguide")
def userguide() -> str:
    """The packaged ebook2pdf user guide."""
    from importlib.resources import files

    return files("ebook2pdf").joinpath("USERGUIDE.md").read_text(encoding="utf-8")


def run() -> None:
    """Serve MCP over stdio (the transport OpenCode and most hosts use)."""
    import logging
    import sys

    # stdout is the JSON-RPC channel; all diagnostics must stay on stderr.
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING, force=True)
    logging.getLogger("weasyprint").setLevel(logging.ERROR)
    mcp.run()


if __name__ == "__main__":
    run()
