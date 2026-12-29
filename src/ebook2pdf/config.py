"""Configuration, environment and external-tool discovery."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path


class Style(StrEnum):
    MANNING = "manning"
    OREILLY = "oreilly"
    PACKT = "packt"
    BPB = "bpb"
    RHEINWERK = "rheinwerk"
    WILEY = "wiley"
    CRC = "crc"
    IOP = "iop"
    LEANPUB = "leanpub"
    ZAVORA = "zavora"


class Engine(StrEnum):
    DETERMINISTIC = "deterministic"
    AUTO = "auto"
    LLM = "llm"


class PageSize(StrEnum):
    A4 = "A4"
    LETTER = "Letter"
    LEGAL = "Legal"


# Keep normal prose consistent across generated document formats.
DEFAULT_BODY_ALIGNMENT = "justify"


STYLE_LABELS = {
    Style.MANNING: "Manning 'in Action' inspired (no branding)",
    Style.OREILLY: "O'Reilly Programming inspired (no branding)",
    Style.PACKT: "Packt inspired (no branding)",
    Style.BPB: "BPB inspired (no branding)",
    Style.RHEINWERK: "Rheinwerk inspired (no branding)",
    Style.WILEY: "Wiley inspired (no branding)",
    Style.CRC: "CRC Press inspired (no branding)",
    Style.IOP: "IOP Publishing inspired (no branding)",
    Style.LEANPUB: "Leanpub inspired (no branding)",
    Style.ZAVORA: "Zavora inspired (no branding)",
}

STYLE_NAMES = ", ".join(style.value for style in Style)

STYLE_FILES = {
    Style.MANNING: "manning.css",
    Style.OREILLY: "oreilly.css",
    Style.PACKT: "packt.css",
    Style.BPB: "bpb.css",
    Style.RHEINWERK: "rheinwerk.css",
    Style.WILEY: "wiley.css",
    Style.CRC: "crc.css",
    Style.IOP: "iop.css",
    Style.LEANPUB: "leanpub.css",
    Style.ZAVORA: "zavora.css",
}

# top, bottom, left, right in centimetres; keep in sync with the CSS @page rules.
STYLE_MARGINS_CM = {
    Style.MANNING: (2.35, 2.35, 2.0, 2.0),
    Style.OREILLY: (2.4, 2.4, 2.1, 2.1),
    Style.PACKT: (2.35, 2.35, 2.0, 2.0),
    Style.BPB: (2.35, 2.35, 2.0, 2.0),
    Style.RHEINWERK: (2.4, 2.4, 2.1, 2.1),
    Style.WILEY: (2.4, 2.4, 2.1, 2.1),
    Style.CRC: (2.35, 2.35, 2.0, 2.0),
    Style.IOP: (2.4, 2.4, 2.1, 2.1),
    Style.LEANPUB: (2.35, 2.35, 2.0, 2.0),
    Style.ZAVORA: (2.35, 2.35, 2.0, 2.0),
}

STYLE_ATTACHMENT_RIGHT_CM = {style: margins[3] for style, margins in STYLE_MARGINS_CM.items()}

SUPPORTED_EXTENSIONS = {
    "epub": "EPUB (native)",
    "html": "HTML (native)",
    "htm": "HTML (native)",
    "xhtml": "XHTML (native)",
    "md": "Markdown (native)",
    "markdown": "Markdown (native)",
    "txt": "Plain text (via Calibre)",
    "docx": "Word (via Calibre or Pandoc)",
    "odt": "OpenDocument (via Calibre)",
    "rtf": "Rich Text (via Calibre)",
    "mobi": "Mobipocket (via Calibre)",
    "azw": "Kindle (via Calibre)",
    "azw3": "Kindle (via Calibre)",
    "fb2": "FictionBook (via Calibre)",
    "lit": "Microsoft Reader (via Calibre)",
    "pdb": "PalmDoc (via Calibre)",
    "pdf": "PDF (reflow via Calibre; lossy)",
    "cbz": "Comic archive (via Calibre)",
}

CALIBRE_EXTENSIONS = {
    "txt",
    "docx",
    "odt",
    "rtf",
    "mobi",
    "azw",
    "azw3",
    "fb2",
    "lit",
    "pdb",
    "pdf",
    "cbz",
}


@dataclass(slots=True)
class LLMSettings:
    """Optional LLM overrides; empty fields mean auto-detect.

    Without an ``api_url`` override, ebook2pdf probes local
    OpenAI/Anthropic-compatible servers — Basalt (:18080) first, then
    Strata (:8090), then Ollama at ``ollama_url`` — and uses the model
    they serve.
    """

    api_key: str = ""
    api_url: str = ""
    model: str = ""
    ollama_url: str = "http://127.0.0.1:11434"
    timeout: float = 60.0

    @classmethod
    def from_env(cls) -> LLMSettings:
        return cls(
            api_key=os.environ.get("EBOOK2PDF_API_KEY", "").strip(),
            api_url=os.environ.get("EBOOK2PDF_API_URL", "").strip(),
            model=os.environ.get("EBOOK2PDF_API_MODEL", "").strip(),
            ollama_url=os.environ.get("EBOOK2PDF_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/"),
        )


def executable(name: str) -> str | None:
    return shutil.which(name)


def default_workdir(input_path: Path) -> Path:
    return input_path.with_name(f".{input_path.stem}.ebook2pdf-work")


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path
