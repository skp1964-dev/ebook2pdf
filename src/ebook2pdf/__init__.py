"""ebook2pdf: clean, margin-safe PDFs from poorly formatted ebooks."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("ebook2pdf")
except PackageNotFoundError:  # pragma: no cover - uninstalled checkout
    __version__ = "not installed"
