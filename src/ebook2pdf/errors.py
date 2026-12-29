"""Project-specific exceptions with actionable messages."""

from __future__ import annotations


class Ebook2PDFError(Exception):
    """Base class for expected, user-facing failures."""


class UnsupportedFormatError(Ebook2PDFError):
    """The input extension is not in the supported set."""


class MissingToolError(Ebook2PDFError):
    """An external tool required for this input format is missing."""


class ConversionError(Ebook2PDFError):
    """An input could not be converted or parsed."""


class RenderError(Ebook2PDFError):
    """WeasyPrint could not produce the PDF."""


class VerificationError(Ebook2PDFError):
    """The generated PDF failed the layout checks."""


class FetchError(Ebook2PDFError):
    """A web document could not be downloaded or parsed."""


class RobotsDisallowedError(FetchError):
    """robots.txt forbids fetching the requested URL."""
