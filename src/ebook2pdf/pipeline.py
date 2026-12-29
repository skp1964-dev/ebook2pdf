"""End-to-end conversion pipeline shared by the CLI and GUI."""

from __future__ import annotations

import shutil
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path

from .config import Engine, PageSize, Style
from .errors import Ebook2PDFError, VerificationError
from .ingest import ingest_book
from .llm import LLMClient, normalize_book_titles
from .model import Book
from .progress import (
    STAGE_AGENT,
    STAGE_INGEST,
    STAGE_LAYOUT_FIX,
    STAGE_LLM,
    STAGE_STYLE,
    ProgressCallback,
    emit,
)
from .render import RenderOptions, RenderResult, render_book
from .style_detect import detect_style


@dataclass(slots=True)
class ConvertOptions:
    style: Style | None = None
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
    agent_prompt: str = ""
    llm_apply: bool = False


@dataclass(slots=True)
class ConversionResult:
    pdf: Path
    book: Book
    render: RenderResult
    workdir: Path
    style: Style = Style.MANNING
    style_auto: bool = False
    elapsed: float = 0.0
    warnings: list[str] = field(default_factory=list)


@dataclass(slots=True)
class BatchItem:
    source: str
    output: Path | None
    ok: bool
    result: ConversionResult | None = None
    error: str = ""
    elapsed: float = 0.0


@dataclass(slots=True)
class BatchResult:
    items: list[BatchItem] = field(default_factory=list)
    elapsed: float = 0.0

    @property
    def successes(self) -> list[BatchItem]:
        return [item for item in self.items if item.ok]

    @property
    def failures(self) -> list[BatchItem]:
        return [item for item in self.items if not item.ok]

    @property
    def ok(self) -> bool:
        return bool(self.items) and not self.failures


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


def _source_stem(source: Path | str) -> str:
    if isinstance(source, str) and source.startswith(("http://", "https://")):
        name = source.rstrip("/").rsplit("/", 1)[-1] or "book"
        return Path(name).stem or "book"
    path = Path(source)
    return path.stem if path.suffix else path.name


def _batch_target(source: Path | str, output_dir: Path | None, used: set[Path]) -> Path:
    if output_dir is None:
        target = output_for(source, None)
    else:
        stem = _source_stem(source)
        target = output_dir / f"{stem}.pdf"
        n = 2
        while target in used:
            target = output_dir / f"{stem}-{n}.pdf"
            n += 1
    used.add(target)
    return target


def convert_many(
    sources: list[str],
    options: ConvertOptions | None = None,
    *,
    output_dir: Path | None = None,
    fail_fast: bool = False,
    on_start: Callable[[int, int, str], None] | None = None,
    on_finish: Callable[[BatchItem], None] | None = None,
    progress: ProgressCallback | None = None,
) -> BatchResult:
    """Convert sources sequentially, collecting failures instead of aborting."""
    options = options or ConvertOptions()
    batch = BatchResult()
    started = time.monotonic()
    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
    used: set[Path] = set()
    total = len(sources)
    for index, source in enumerate(sources, start=1):
        if on_start:
            on_start(index, total, source)
        target = _batch_target(source, output_dir, used)
        item = BatchItem(source=source, output=target, ok=False)
        began = time.monotonic()
        try:
            item.result = convert(source, target, options, progress=progress)
            item.ok = True
        except Exception as exc:  # noqa: BLE001 - batch reports every failure
            item.error = str(exc)
        item.elapsed = time.monotonic() - began
        batch.items.append(item)
        if on_finish:
            on_finish(item)
        if fail_fast and not item.ok:
            break
    batch.elapsed = time.monotonic() - started
    return batch


def convert(
    source: Path | str,
    output: Path | None = None,
    options: ConvertOptions | None = None,
    *,
    progress: ProgressCallback | None = None,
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
        raise Ebook2PDFError(
            f"Output already exists: {target} (pass --force or force=true to overwrite)"
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    workdir = _make_workdir(source_path, options, target)
    warnings: list[str] = []
    try:
        emit(progress, STAGE_INGEST, started=True)
        ingest_began = time.monotonic()
        book = ingest_book(
            source_path,
            workdir,
            title=options.title,
            author=options.author,
            cover=options.cover,
        )
        emit(
            progress,
            STAGE_INGEST,
            detail=f"{len(book.chapters)} chapters",
            elapsed=time.monotonic() - ingest_began,
        )
        if options.title:
            book.title = options.title
        if options.author:
            book.author = options.author
        if options.cover:
            book.cover_path = options.cover
        warnings.extend(book.warnings)
        emit(progress, STAGE_STYLE, started=True)
        style_began = time.monotonic()
        resolved_style = options.style or detect_style(book) or Style.MANNING
        emit(
            progress,
            STAGE_STYLE,
            detail=f"{resolved_style.value}{' (auto)' if options.style is None else ''}",
            elapsed=time.monotonic() - style_began,
        )

        if options.agent:
            from .agent import AgentReviewer

            emit(progress, STAGE_AGENT, started=True)
            agent_began = time.monotonic()
            agent_detail = "skipped"
            try:
                review = AgentReviewer().review(book, extra_prompt=options.agent_prompt)
                warnings.append(review.summary())
                warnings.extend(f"agent fix: {c}" for c in review.changes)
                if review.status and not review.status.reachable:
                    warnings.append(
                        "Agent requested but no model is reachable "
                        f"({review.status.provider}: {review.status.detail or 'unavailable'})"
                    )
                if review.status:
                    reach = "reachable" if review.status.reachable else "unreachable"
                    agent_detail = f"{review.status.provider}: {reach}"
                else:
                    agent_detail = "done"
            except Exception as exc:
                warnings.append(f"Agent pass skipped: {exc}")
            emit(
                progress,
                STAGE_AGENT,
                detail=agent_detail,
                elapsed=time.monotonic() - agent_began,
            )
        elif options.llm or options.engine in (Engine.LLM, Engine.AUTO):
            emit(progress, STAGE_LLM, started=True)
            llm_began = time.monotonic()
            llm_detail = "unreachable"
            client = LLMClient()
            status = client.status()
            if status.reachable and status.model:
                try:
                    changes = normalize_book_titles(book, client)
                    warnings.extend(f"LLM title fix: {c}" for c in changes)
                    if not changes:
                        warnings.append("LLM reachable but found no suspicious titles.")
                    llm_detail = f"{status.model}: {len(changes)} title fixes"
                except Exception as exc:
                    warnings.append(f"LLM pass skipped: {exc}")
                    llm_detail = f"{status.model}: skipped"
            else:
                warnings.append(
                    "LLM requested but no model is reachable "
                    f"({status.provider}: {status.detail or 'unavailable'})"
                )
                llm_detail = f"{status.provider}: unreachable"
            emit(
                progress,
                STAGE_LLM,
                detail=llm_detail,
                elapsed=time.monotonic() - llm_began,
            )

        render_options = RenderOptions(
            style=resolved_style,
            page_size=options.page_size,
            toc_depth=options.toc_depth,
            attachments=options.attachments,
            verify=options.verify,
            strict=options.strict,
            defer_strict=options.agent,
        )
        render = render_book(book, target, render_options, progress=progress)

        verification = render.verification
        if (
            options.agent
            and verification is not None
            and (verification.media_out or verification.equation_issues)
        ):
            from .agent import AgentReviewer

            emit(progress, STAGE_LAYOUT_FIX, started=True)
            fix_began = time.monotonic()
            fix_detail = "skipped"
            try:
                layout = AgentReviewer().review_layout(
                    verification,
                    extra_prompt=options.agent_prompt,
                )
                warnings.append(layout.summary())
                media_guard = bool(verification.media_out) and "fit_media" in layout.actions
                math_guard = (
                    bool(verification.equation_issues) and "align_equations" in layout.actions
                )
                if media_guard or math_guard:
                    guarded = render_book(
                        book,
                        target,
                        replace(
                            render_options,
                            media_guard=media_guard,
                            math_guard=math_guard,
                        ),
                        progress=progress,
                    )
                    after_media = (
                        len(guarded.verification.media_out)
                        if guarded.verification is not None
                        else 0
                    )
                    after_equations = (
                        len(guarded.verification.equation_issues)
                        if guarded.verification is not None
                        else 0
                    )
                    warnings.append(
                        f"layout fix: {', '.join(layout.actions)}; media outside "
                        f"{len(verification.media_out)} -> {after_media}; equation "
                        f"issues {len(verification.equation_issues)} -> {after_equations}"
                    )
                    render = guarded
                    fix_detail = f"applied: {', '.join(layout.actions)}"
                else:
                    fix_detail = "reviewed"
            except Exception as exc:
                warnings.append(f"Agent layout pass skipped: {exc}")
            emit(
                progress,
                STAGE_LAYOUT_FIX,
                detail=fix_detail,
                elapsed=time.monotonic() - fix_began,
            )

        if options.strict and render.verification is not None and not render.verification.ok:
            raise VerificationError(render.verification.summary())

        return ConversionResult(
            pdf=target,
            book=book,
            render=render,
            workdir=workdir,
            style=resolved_style,
            style_auto=options.style is None,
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
    except Exception:
        shutil.rmtree(workdir, ignore_errors=True)
        raise
    if cleanup:
        shutil.rmtree(workdir, ignore_errors=True)
    return book
