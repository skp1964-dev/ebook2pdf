"""Environment and dependency diagnostics for ``ebook2pdf doctor``."""

from __future__ import annotations

import importlib.metadata
import platform
import sys
from dataclasses import dataclass
from importlib.util import find_spec

from .config import SUPPORTED_EXTENSIONS, executable
from .llm import LLMClient
from .skill import find_skill_path


@dataclass(slots=True)
class Check:
    name: str
    ok: bool
    detail: str


def _version(package: str) -> str:
    try:
        return importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError:
        return "not installed"


def checks() -> list[Check]:
    result = [
        Check("Python", sys.version_info >= (3, 12), platform.python_version()),
        Check("WeasyPrint", True, _version("weasyprint")),
        Check("PyMuPDF", True, _version("pymupdf")),
        Check("BeautifulSoup", True, _version("beautifulsoup4")),
        Check("EbookLib", True, _version("ebooklib")),
        Check("Markdown", True, _version("markdown")),
        Check("Typer", True, _version("typer")),
    ]
    calibre = executable("ebook-convert")
    result.append(
        Check(
            "Calibre ebook-convert",
            calibre is not None,
            calibre or "missing — needed for MOBI/AZW3/DOCX/ODT/RTF/PDF/TXT",
        )
    )
    pandoc = executable("pandoc")
    result.append(
        Check(
            "Pandoc",
            pandoc is not None,
            pandoc or "optional — useful for DOCX/ODT/Markdown cross-checks",
        )
    )
    result.append(
        Check(
            "Output fonts",
            executable("fc-list") is not None,
            "fontconfig available" if executable("fc-list") else "fontconfig not found",
        )
    )
    result.append(
        Check(
            "GUI (PySide6)",
            find_spec("PySide6") is not None,
            "PySide6 available"
            if find_spec("PySide6") is not None
            else "optional — uv sync --extra gui / python3-pyside6.qtwidgets",
        )
    )
    result.append(
        Check(
            "GUI (Tk)",
            find_spec("tkinter") is not None,
            "tkinter available" if find_spec("tkinter") is not None else "optional",
        )
    )
    result.append(
        Check(
            "MCP server",
            find_spec("mcp") is not None,
            "mcp available" if find_spec("mcp") is not None else "optional — uv sync --extra mcp",
        )
    )
    result.append(
        Check(
            "Debian packaging",
            executable("dpkg-buildpackage") is not None and executable("dh") is not None,
            "dpkg-buildpackage + debhelper"
            if executable("dpkg-buildpackage") and executable("dh")
            else "install dpkg-dev/debhelper to build .deb",
        )
    )
    skill = find_skill_path()
    result.append(
        Check(
            "Agent skill",
            True,
            str(skill) if skill else "using packaged AGENT_GUIDE.md fallback",
        )
    )
    llm = LLMClient().status()
    result.append(
        Check(
            "LLM model",
            llm.reachable and bool(llm.model),
            (
                f"{llm.provider}:{llm.model or '—'} at {llm.url or '—'} "
                f"({llm.detail or 'not configured'})"
            ),
        )
    )
    return result


def formats() -> dict[str, str]:
    return dict(sorted(SUPPORTED_EXTENSIONS.items()))


def style_summary() -> dict[str, str]:
    return {
        "manning": "Manning 'in Action' inspired: sans body, blue accents, code panels.",
        "oreilly": "O'Reilly Programming inspired: serif body, green/black accents, code panels.",
        "packt": "Packt inspired: sans body, orange accents, warm code panels.",
        "bpb": "BPB inspired: sans body, navy/teal accents, cool code panels.",
        "rheinwerk": "Rheinwerk inspired: serif body, deep blue/orange accents.",
        "wiley": "Wiley inspired: serif body, navy/blue accents, pale blue panels.",
        "crc": "CRC Press inspired: serif body, scholarly blue accents, grey panels.",
        "iop": "IOP Publishing inspired: serif body, teal accents, Franklin Gothic headings.",
        "leanpub": "Leanpub inspired: sans body, orange accents, simple code panels.",
        "zavora": "Zavora inspired: sans body, green accents, dark technical panels.",
    }


def version_info() -> str:
    return (
        f"ebook2pdf {_version('ebook2pdf')} "
        f"(Python {platform.python_version()}, {platform.system()})"
    )
