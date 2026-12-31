"""Tests for the Calibre fallback converter (ingest/calibre.py)."""

from __future__ import annotations

from pathlib import Path

import pytest

from ebook2pdf.errors import ConversionError, MissingToolError
from ebook2pdf.ingest.calibre import convert_to_epub


def test_convert_to_epub_missing_tool(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Missing ebook-convert binary raises MissingToolError."""
    import ebook2pdf.ingest.calibre as calibre_mod

    monkeypatch.setattr(calibre_mod, "executable", lambda name: None)
    with pytest.raises(MissingToolError, match="ebook-convert"):
        convert_to_epub(tmp_path / "input.mobi", tmp_path / "work")


def test_convert_to_epub_timeout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Timeout during conversion raises ConversionError."""
    import ebook2pdf.ingest.calibre as calibre_mod

    class FakeCompleted:
        returncode = 1
        stdout = ""
        stderr = ""

    def fake_run(command, capture_output, text, timeout, check):
        raise subprocess.TimeoutExpired(command, timeout)

    import subprocess

    monkeypatch.setattr(calibre_mod.subprocess, "run", fake_run)
    monkeypatch.setattr(calibre_mod, "executable", lambda name: "/usr/bin/ebook-convert")
    with pytest.raises(ConversionError, match="timed out"):
        convert_to_epub(tmp_path / "input.mobi", tmp_path / "work")


def test_convert_to_epub_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Non-zero exit code raises ConversionError with stderr."""
    import ebook2pdf.ingest.calibre as calibre_mod

    class FakeCompleted:
        returncode = 1
        stdout = ""
        stderr = "calibre failed: unsupported format"

    def fake_run(command, capture_output, text, timeout, check):
        return FakeCompleted()

    monkeypatch.setattr(calibre_mod.subprocess, "run", fake_run)
    monkeypatch.setattr(calibre_mod, "executable", lambda name: "/usr/bin/ebook-convert")
    with pytest.raises(ConversionError, match="could not convert"):
        convert_to_epub(tmp_path / "input.mobi", tmp_path / "work")


def test_convert_to_epub_success(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Successful conversion returns the EPUB path."""
    import ebook2pdf.ingest.calibre as calibre_mod

    class FakeCompleted:
        returncode = 0
        stdout = ""
        stderr = ""

    def fake_run(command, capture_output, text, timeout, check):
        # Create the output file as calibre would
        Path(command[2]).write_bytes(b"fake epub")
        return FakeCompleted()

    monkeypatch.setattr(calibre_mod.subprocess, "run", fake_run)
    monkeypatch.setattr(calibre_mod, "executable", lambda name: "/usr/bin/ebook-convert")

    input_file = tmp_path / "input.mobi"
    input_file.write_bytes(b"fake mobi")
    output = convert_to_epub(input_file, tmp_path / "work")
    assert output == tmp_path / "work" / "calibre-input.epub"
    assert output.exists()
    assert output.read_bytes() == b"fake epub"
