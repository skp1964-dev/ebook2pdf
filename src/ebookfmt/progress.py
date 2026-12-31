"""Progress events for long-running conversions.

The pipeline and renderer emit one ProgressEvent when a stage starts and
another when it finishes, so callers (CLI, GUI, MCP) can show that work is
happening while a book is ingested, laid out or verified.  Progress is
optional: every entry point works without a callback.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(slots=True)
class ProgressEvent:
    """One milestone of a conversion run.

    ``started`` is True when a stage begins; ``detail`` carries context such
    as chapter or page counts, and ``elapsed`` is the wall-clock seconds the
    stage took (always 0.0 for start events).
    """

    stage: str
    detail: str = ""
    started: bool = False
    elapsed: float = 0.0


ProgressCallback = Callable[[ProgressEvent], None]

# Stage names emitted by the pipeline and the renderer.
STAGE_FETCH = "fetch"
STAGE_EXPORT = "export"
STAGE_INGEST = "ingest"
STAGE_STYLE = "style"
STAGE_LLM = "llm"
STAGE_AGENT = "agent"
STAGE_HTML = "html"
STAGE_LAYOUT = "layout"
STAGE_PDF = "pdf"
STAGE_ATTACHMENTS = "attachments"
STAGE_VERIFY = "verify"
STAGE_LAYOUT_FIX = "layout-fix"


def emit(
    callback: ProgressCallback | None,
    stage: str,
    *,
    detail: str = "",
    started: bool = False,
    elapsed: float = 0.0,
) -> None:
    """Report ``stage`` to ``callback`` when one is set."""
    if callback is not None:
        callback(ProgressEvent(stage=stage, detail=detail, started=started, elapsed=elapsed))
