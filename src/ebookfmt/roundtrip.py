"""Round-trip coverage checks: source book -> PDF -> extracted text."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from .model import Book


@dataclass(slots=True)
class RoundTripReport:
    pdf: Path
    source_chars: int
    pdf_chars: int
    text_coverage: float
    code_coverage: float
    code_blocks: int
    missing_tokens: list[str] = field(default_factory=list)
    missing_code: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.text_coverage >= 0.95 and self.code_coverage >= 0.90

    def summary(self) -> str:
        return (
            f"round-trip: text={self.text_coverage:.1%} "
            f"code={self.code_coverage:.1%} "
            f"({self.source_chars} source chars, {self.pdf_chars} PDF chars, "
            f"{self.code_blocks} code blocks)"
        )


def _normalize(text: str) -> str:
    text = text.replace("\u00ad", "")
    text = re.sub(r"(\w)[\u2010-\u2015-]\s*\n\s*(\w)", r"\1\2", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip().lower()


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", _normalize(text))


def extract_pdf_text(path: Path) -> str:
    doc = pymupdf.open(path)
    return "\n".join(doc[i].get_text() for i in range(doc.page_count))


def check_roundtrip(book: Book, pdf_path: Path) -> RoundTripReport:
    source_text = book.plain_text()
    pdf_text = extract_pdf_text(pdf_path)
    source_norm = _normalize(source_text)
    pdf_norm = _normalize(pdf_text)
    source_tokens = [
        token
        for token in re.findall(r"[a-zA-Z0-9_./:+#-]{4,}", source_norm)
        if token not in {"http", "https", "www", "com", "html", "span", "class"}
    ]
    pdf_tokens = set(re.findall(r"[a-zA-Z0-9_./:+#-]{4,}", pdf_norm))
    seen = [token for token in source_tokens if token in pdf_tokens]
    coverage = len(seen) / len(source_tokens) if source_tokens else 1.0
    missing = [token for token in source_tokens if token not in pdf_tokens][:40]

    code_total = 0
    code_seen = 0
    missing_code: list[str] = []
    pdf_compact = _compact(pdf_text)
    for block in book.code_blocks:
        code_total += 1
        block_compact = _compact(block.text)
        if not block_compact:
            code_seen += 1
            continue
        sample = block_compact[: min(80, len(block_compact))]
        tail = block_compact[-min(40, len(block_compact)) :]
        if sample and sample in pdf_compact and tail in pdf_compact:
            code_seen += 1
        else:
            missing_code.append(block.filename)
    code_coverage = code_seen / code_total if code_total else 1.0
    return RoundTripReport(
        pdf=pdf_path,
        source_chars=len(source_text),
        pdf_chars=len(pdf_text),
        text_coverage=coverage,
        code_coverage=code_coverage,
        code_blocks=code_total,
        missing_tokens=missing,
        missing_code=missing_code[:20],
    )
