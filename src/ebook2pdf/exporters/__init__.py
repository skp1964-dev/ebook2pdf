"""Final-output format selection and source-document exporters."""

from __future__ import annotations

from collections.abc import Callable
from enum import StrEnum
from pathlib import Path

from ..config import Style
from ..errors import ConversionError, UnsupportedFormatError
from ..model import Book
from .docx import write_docx
from .epub import write_epub
from .html import write_single_html
from .latex import write_latex
from .odt import write_odt
from .typst import write_typst


class OutputFormat(StrEnum):
    """Final artifact selected by ``convert`` (PDF remains the default)."""

    PDF = "pdf"
    EPUB = "epub"
    HTML = "html"
    TYPST = "typst"
    LATEX = "latex"
    ODT = "odt"
    DOCX = "docx"

    @property
    def suffix(self) -> str:
        return {
            OutputFormat.PDF: ".pdf",
            OutputFormat.EPUB: ".epub",
            OutputFormat.HTML: ".html",
            OutputFormat.TYPST: ".typ",
            OutputFormat.LATEX: ".tex",
            OutputFormat.ODT: ".odt",
            OutputFormat.DOCX: ".docx",
        }[self]


_ALIASES = {"typ": OutputFormat.TYPST, "tex": OutputFormat.LATEX}
_EXTENSIONS = {
    ".pdf": OutputFormat.PDF,
    ".epub": OutputFormat.EPUB,
    ".html": OutputFormat.HTML,
    ".htm": OutputFormat.HTML,
    ".odt": OutputFormat.ODT,
    ".docx": OutputFormat.DOCX,
    ".typ": OutputFormat.TYPST,
    ".typst": OutputFormat.TYPST,
    ".tex": OutputFormat.LATEX,
}
NON_PDF_FORMATS = tuple(item for item in OutputFormat if item is not OutputFormat.PDF)


def format_extensions(fmt: OutputFormat) -> tuple[str, ...]:
    """Every file extension (with leading dot) that selects this output format."""
    return tuple(sorted(ext for ext, target in _EXTENSIONS.items() if target is fmt))


def format_aliases(fmt: OutputFormat) -> tuple[str, ...]:
    """Short names accepted for this format, such as ``typ`` or ``tex``."""
    return tuple(sorted(name for name, target in _ALIASES.items() if target is fmt))


def parse_output_format(value: OutputFormat | str | None) -> OutputFormat | None:
    """Parse a requested format name, returning ``None`` for no override."""
    if value is None or value == "":
        return None
    if isinstance(value, OutputFormat):
        return value
    normalized = str(value).strip().lower().lstrip(".")
    if normalized in _ALIASES:
        return _ALIASES[normalized]
    try:
        return OutputFormat(normalized)
    except ValueError:
        choices = ", ".join(item.value for item in OutputFormat)
        raise UnsupportedFormatError(
            f"Unsupported output format {value!r}. Choose one of: {choices}."
        ) from None


def resolve_output_format(
    output: Path | None,
    requested: OutputFormat | str | None = None,
) -> OutputFormat:
    """Resolve an explicit format first, then a recognizable output suffix, then PDF."""
    explicit = parse_output_format(requested)
    suffix_format = _EXTENSIONS.get(output.suffix.lower()) if output is not None else None
    if explicit is not None and suffix_format is not None and explicit is not suffix_format:
        raise ConversionError(
            f"Output path {output} has a {suffix_format.value} suffix but "
            f"--format selects {explicit.value}. Use a matching suffix or omit --format."
        )
    return explicit or suffix_format or OutputFormat.PDF


def write_export(
    book: Book,
    output: Path,
    output_format: OutputFormat | str,
    *,
    assets_dir: Path | None = None,
    style: Style | None = None,
) -> Path:
    """Write a non-PDF output through its format-specific adapter."""
    fmt = parse_output_format(output_format)
    if fmt is None or fmt is OutputFormat.PDF:
        raise ConversionError("PDF output must use the existing render pipeline.")
    if fmt is OutputFormat.EPUB:
        return write_epub(book, assets_dir or book.workdir or output.parent, output)
    if fmt is OutputFormat.HTML:
        return write_single_html(book, assets_dir or book.workdir or output.parent, output)
    if fmt is OutputFormat.ODT:
        return write_odt(book, output, assets_dir=assets_dir, style=style)
    if fmt is OutputFormat.DOCX:
        return write_docx(book, output, assets_dir=assets_dir, style=style)
    writers: dict[OutputFormat, Callable[..., Path]] = {
        OutputFormat.TYPST: write_typst,
        OutputFormat.LATEX: write_latex,
    }
    return writers[fmt](book, output, assets_dir=assets_dir, style=style)


__all__ = [
    "NON_PDF_FORMATS",
    "OutputFormat",
    "format_aliases",
    "format_extensions",
    "parse_output_format",
    "resolve_output_format",
    "write_epub",
    "write_export",
    "write_latex",
    "write_docx",
    "write_odt",
    "write_single_html",
    "write_typst",
]
