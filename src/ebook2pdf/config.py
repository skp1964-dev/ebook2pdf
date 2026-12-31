"""Configuration, environment and external-tool discovery."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python < 3.11 fallback
    import tomli as tomllib  # type: ignore[no-redef,import-not-found]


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
class LLMServer:
    """A single LLM endpoint in the probe list."""

    name: str
    url: str
    model: str = ""  # empty means auto-detect from /models


DEFAULT_SERVERS: list[LLMServer] = [
    # Exception: this host's basalt setup is probed first with qwen4-stp-2.
    LLMServer("basalt", "http://127.0.0.1:18080/v1", "qwen4-stp-2"),
    # Default basalt port as second priority.
    LLMServer("basalt", "http://127.0.0.1:8080/v1"),
    # Default ports for the remaining servers.
    LLMServer("ollama", "http://127.0.0.1:11434/v1"),
    LLMServer("strata", "http://127.0.0.1:8090/v1"),
]


@dataclass(slots=True)
class LLMSettings:
    """Optional LLM overrides; empty fields mean auto-detect.

    Without an ``api_url`` override, ebook2pdf probes local
    OpenAI/Anthropic-compatible servers in this order:

    1. Basalt at 127.0.0.1:18080 (this host's setup, model ``qwen4-stp-2``)
    2. Basalt at the default port 127.0.0.1:8080 (auto-detect model)
    3. Ollama at 127.0.0.1:11434 (auto-detect model)
    4. Strata at 127.0.0.1:8090 (auto-detect model)

    The first reachable server wins.  A custom ``ollama_url`` replaces the
    default ollama entry.  Set ``api_url`` to skip probing entirely.
    """

    api_key: str = ""
    api_url: str = ""
    model: str = ""
    ollama_url: str = "http://127.0.0.1:11434"
    timeout: float = 60.0
    servers: list[LLMServer] = field(default_factory=list)

    @classmethod
    def from_env(cls) -> LLMSettings:
        return cls(
            api_key=os.environ.get("EBOOK2PDF_API_KEY", "").strip(),
            api_url=os.environ.get("EBOOK2PDF_API_URL", "").strip(),
            model=os.environ.get("EBOOK2PDF_API_MODEL", "").strip(),
            ollama_url=os.environ.get("EBOOK2PDF_OLLAMA_URL", "http://127.0.0.1:11434")
            .strip()
            .rstrip("/"),
        )

    @classmethod
    def from_toml(cls, path: Path) -> LLMSettings:
        """Load LLM settings from a TOML configuration file."""
        with path.open("rb") as fh:
            data = tomllib.load(fh)
        llm = data.get("llm", {})
        servers = []
        for srv in llm.get("servers", []):
            servers.append(
                LLMServer(
                    name=str(srv.get("name", "custom")),
                    url=str(srv.get("url", "")).rstrip("/") + "/v1"
                    if not str(srv.get("url", "")).endswith("/v1")
                    else str(srv.get("url", "")).rstrip("/"),
                    model=str(srv.get("model", "")),
                )
            )
        return cls(
            api_key=str(llm.get("api_key", "")).strip(),
            api_url=str(llm.get("api_url", "")).strip(),
            model=str(llm.get("model", "")).strip(),
            ollama_url=str(llm.get("ollama_url", "http://127.0.0.1:11434")).strip().rstrip("/"),
            timeout=float(llm.get("timeout", 60.0)),
            servers=servers,
        )


def find_toml_config() -> Path | None:
    """Locate an ebook2pdf TOML config file.

    Search order: ``./ebook2pdf.toml``, then
    ``~/.config/ebook2pdf/ebook2pdf.toml``, then ``~/.ebook2pdf.toml``.
    """
    candidates = [
        Path.cwd() / "ebook2pdf.toml",
        Path.home() / ".config" / "ebook2pdf" / "ebook2pdf.toml",
        Path.home() / ".ebook2pdf.toml",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def load_llm_settings() -> LLMSettings:
    """Load LLM settings from TOML config, then environment, then defaults.

    TOML values are the base; environment variables override them; CLI
    options (applied later in the pipeline) override everything.
    """
    settings = LLMSettings()
    toml_path = find_toml_config()
    if toml_path is not None:
        settings = LLMSettings.from_toml(toml_path)
    env_settings = LLMSettings.from_env()
    # Environment overrides TOML
    if env_settings.api_key:
        settings.api_key = env_settings.api_key
    if env_settings.api_url:
        settings.api_url = env_settings.api_url
    if env_settings.model:
        settings.model = env_settings.model
    if env_settings.ollama_url != "http://127.0.0.1:11434":
        settings.ollama_url = env_settings.ollama_url
    return settings


def executable(name: str) -> str | None:
    return shutil.which(name)


def default_workdir(input_path: Path) -> Path:
    return input_path.with_name(f".{input_path.stem}.ebook2pdf-work")


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path
