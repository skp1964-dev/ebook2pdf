"""Input format detection."""

from __future__ import annotations

import zipfile
from pathlib import Path

from ..config import CALIBRE_EXTENSIONS, SUPPORTED_EXTENSIONS
from ..errors import UnsupportedFormatError


def detect_source(source: Path | str) -> str:
    if isinstance(source, str) and source.startswith(("http://", "https://")):
        return "html"
    path = Path(source)
    if path.is_dir():
        return "html_dir"
    suffix = path.suffix.lower().lstrip(".")
    if suffix == "epub":
        return "epub"
    if suffix in {"html", "htm", "xhtml"}:
        return "html"
    if suffix in {"md", "markdown"}:
        return "markdown"
    if suffix == "zip":
        return "zip"
    if suffix in CALIBRE_EXTENSIONS:
        return "calibre"
    supported = ", ".join(f".{ext}" for ext in sorted(SUPPORTED_EXTENSIONS))
    raise UnsupportedFormatError(
        f"Unsupported input: {path.name or path}. Supported: {supported}, directories and URLs."
    )


def extract_zip(path: Path, target: Path) -> Path:
    """Safely unpack a zip and return the directory containing the payload."""
    target.mkdir(parents=True, exist_ok=True)
    root = target.resolve()
    with zipfile.ZipFile(path) as archive:
        for member in archive.infolist():
            destination = (target / member.filename).resolve()
            if root not in destination.parents and destination != root:
                raise UnsupportedFormatError(f"Refusing unsafe zip member: {member.filename}")
        archive.extractall(target)
    return target
