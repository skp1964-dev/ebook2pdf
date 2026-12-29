"""Stage-level progress reporting for conversions."""

from __future__ import annotations

from pathlib import Path

from ebook2pdf.pipeline import ConvertOptions, convert, convert_many
from ebook2pdf.progress import ProgressEvent, emit

STAGES = ("ingest", "style", "html", "layout", "pdf", "verify")


def test_convert_reports_every_stage(normal_epub: Path, tmp_path: Path) -> None:
    events: list[ProgressEvent] = []
    convert(normal_epub, tmp_path / "out.pdf", ConvertOptions(), progress=events.append)
    for stage in STAGES:
        matching = [event for event in events if event.stage == stage]
        assert matching, f"no progress events for {stage}"
        assert matching[0].started, f"{stage} did not report a start"
        assert not matching[-1].started, f"{stage} reported two completions"
        assert matching[-1].elapsed >= 0.0
    ingest_done = next(e for e in events if e.stage == "ingest" and not e.started)
    assert "chapters" in ingest_done.detail
    layout_done = next(e for e in events if e.stage == "layout" and not e.started)
    assert "pages" in layout_done.detail
    verify_done = next(e for e in events if e.stage == "verify" and not e.started)
    assert verify_done.detail == "ok"


def test_convert_without_callback_still_works(normal_epub: Path, tmp_path: Path) -> None:
    result = convert(normal_epub, tmp_path / "plain.pdf", ConvertOptions())
    assert result.pdf.exists()


def test_convert_many_forwards_progress(markdown_book: Path, tmp_path: Path) -> None:
    events: list[ProgressEvent] = []
    convert_many(
        [markdown_book],
        ConvertOptions(),
        output_dir=tmp_path / "out",
        progress=events.append,
    )
    assert any(event.stage == "layout" for event in events)


def test_emit_helper() -> None:
    emit(None, "ingest")  # no callback: must not raise
    seen: list[ProgressEvent] = []
    emit(seen.append, "layout", detail="3 pages", elapsed=1.5)
    assert seen[0].stage == "layout"
    assert seen[0].detail == "3 pages"
    assert seen[0].elapsed == 1.5
