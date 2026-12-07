"""End-to-end conversion pipeline shared by the CLI and GUI."""

from __future__ import annotations

import shutil
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from .config import Engine, PageSize, Style
from .errors import Ebook2PDFError
from .ingest import ingest_book
from .llm import LLMClient, normalize_book_titles
from .model import Book
from .render import RenderOptions, RenderResult, render_book


@dataclass(slots=True)
class ConvertOptions:
    style: Style = Style.MANNING
    page_size: PageSize = PageSize.A4
    toc_depth: int = 2
    attachments: bool = False
    verify: bool = True
    strict: bool = False
    keep_work: bool = False
    work_dir: Path | None = None
    force: bool = False
    title: str = ""
    author: str = ""
    cover: Path | None = None
    engine: Engine = Engine.DETERMINISTIC
    llm: bool = False
    agent: bool = False
    llm_apply: bool = False


@dataclass(slots=True)
class ConversionResult:
    pdf: Path
    book: Book
    render: RenderResult
    workdir: Path
    elapsed: float = 0.0
    warnings: list[str] = field(default_factory=list)


def output_for(source: Path | str, output: Path | None) -> Path:
    if output is not None:
        return output
    if isinstance(source, str) and source.startswith(("http://", "https://")):
        name = source.rstrip("/").rsplit("/", 1)[-1] or "book"
        return Path.cwd() / (Path(name).stem + ".pdf")
    path = Path(source)
    if path.is_dir():
        return path.with_name(path.name + ".pdf")
    return path.with_suffix(".pdf")


def _make_workdir(source: Path | str, options: ConvertOptions, output: Path) -> Path:
    if options.work_dir:
        workdir = options.work_dir
        workdir.mkdir(parents=True, exist_ok=True)
        return workdir
    if options.keep_work:
        stem = Path(str(source)).stem or "book"
        workdir = output.parent / f".{stem}.ebook2pdf-work"
        workdir.mkdir(parents=True, exist_ok=True)
        return workdir
    return Path(tempfile.mkdtemp(prefix="ebook2pdf-", dir=str(output.parent)))


def convert(
    source: Path | str,
    output: Path | None = None,
    options: ConvertOptions | None = None,
) -> ConversionResult:
    options = options or ConvertOptions()
    start = time.monotonic()
    source_path: Path | str
    if isinstance(source, str) and source.startswith(("http://", "https://")):
        source_path = source
    else:
        source_path = Path(source)
        if not source_path.exists():
            raise Ebook2PDFError(f"Input does not exist: {source_path}")

    target = output_for(source, output)
    if target.exists() and not options.force:
        raise Ebook2PDFError(f"Output already exists: {target} (use --force to overwrite)")
    target.parent.mkdir(parents=True, exist_ok=True)
    workdir = _make_workdir(source_path, options, target)
    warnings: list[str] = []
    try:
        book = ingest_book(
            source_path,
            workdir,
            title=options.title,
            author=options.author,
            cover=options.cover,
        )
        if options.title:
            book.title = options.title
        if options.author:
            book.author = options.author
        if options.cover:
            book.cover_path = options.cover
        warnings.extend(book.warnings)

        if options.agent:
            from .agent import AgentReviewer

            try:
                review = AgentReviewer().review(book)
                warnings.append(review.summary())
                warnings.extend(f"agent fix: {c}" for c in review.changes)
                if review.status and not review.status.reachable:
                    warnings.append(
                        "Agent requested but no model is reachable "
                        f"({review.status.provider}: {review.status.detail or 'unavailable'})"
                    )
            except Exception as exc:
                warnings.append(f"Agent pass skipped: {exc}")
        elif options.llm or options.engine in (Engine.LLM, Engine.AUTO):
            client = LLMClient()
            status = client.status()
            if status.reachable and status.model:
                try:
                    changes = normalize_book_titles(book, client)
                    warnings.extend(f"LLM title fix: {c}" for c in changes)
                    if not changes:
                        warnings.append("LLM reachable but found no suspicious titles.")
                except Exception as exc:
                    warnings.append(f"LLM pass skipped: {exc}")
            else:
                warnings.append(
                    "LLM requested but no model is reachable "
                    f"({status.provider}: {status.detail or 'unavailable'})"
                )

        render = render_book(
            book,
            target,
            RenderOptions(
                style=options.style,
                page_size=options.page_size,
                toc_depth=options.toc_depth,
                attachments=options.attachments,
                verify=options.verify,
                strict=options.strict,
            ),
        )
        return ConversionResult(
            pdf=target,
            book=book,
            render=render,
            workdir=workdir,
            elapsed=time.monotonic() - start,
            warnings=warnings,
        )
    finally:
        if not options.keep_work and not options.work_dir:
            shutil.rmtree(workdir, ignore_errors=True)


def inspect_source(
    source: Path | str,
    *,
    title: str = "",
    author: str = "",
    cleanup: bool = True,
) -> Book:
    """Ingest without rendering, for the ``inspect`` command and tests."""
    source_path = source if isinstance(source, str) else Path(source)
    if not isinstance(source_path, str) and not source_path.exists():
        raise Ebook2PDFError(f"Input does not exist: {source_path}")
    workdir = Path(tempfile.mkdtemp(prefix="ebook2pdf-inspect-"))
    try:
        book = ingest_book(source_path, workdir, title=title, author=author)
        return book
    finally:
        if cleanup:
            shutil.rmtree(workdir, ignore_errors=True)
