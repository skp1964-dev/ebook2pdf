"""Fallback conversion for formats Calibre can read."""

from __future__ import annotations

import subprocess
from pathlib import Path

from ..config import executable
from ..errors import ConversionError, MissingToolError


def convert_to_epub(path: Path, workdir: Path, *, timeout: int = 900) -> Path:
    """Convert an arbitrary Calibre-supported ebook to a temporary EPUB."""
    binary = executable("ebook-convert")
    if not binary:
        raise MissingToolError(
            "Calibre's 'ebook-convert' is required for this format. "
            "Install Calibre (e.g. 'sudo apt install calibre') or convert the "
            "input to EPUB/HTML/Markdown first."
        )
    workdir.mkdir(parents=True, exist_ok=True)
    target = workdir / "calibre-input.epub"
    if target.exists():
        target.unlink()
    command = [
        binary,
        str(path),
        str(target),
        "--output-profile=tablet",
        "--toc-threshold=0",
    ]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ConversionError(f"Calibre timed out after {timeout}s converting {path.name}") from exc
    if completed.returncode != 0 or not target.exists():
        message = (completed.stderr or completed.stdout or "").strip()
        raise ConversionError(f"Calibre could not convert {path.name} to EPUB.\n{message[-2000:]}")
    return target
