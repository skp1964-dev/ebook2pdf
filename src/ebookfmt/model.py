"""Neutral book model shared by every input format and the renderer."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from bs4 import BeautifulSoup


@dataclass(slots=True)
class TocEntry:
    """One rendered table-of-contents entry."""

    level: int
    title: str
    anchor: str


@dataclass(slots=True)
class Chapter:
    """A chapter is a title plus already-sanitised HTML."""

    title: str
    html: str
    label: str = ""
    source: str = ""
    anchor: str = ""
    toc: list[TocEntry] = field(default_factory=list)
    include_in_toc: bool = True

    def text(self) -> str:
        """Return visible text, mainly for round-trip checks."""
        soup = BeautifulSoup(self.html, "lxml")
        return soup.get_text(" ", strip=True)


@dataclass(slots=True)
class CodeBlock:
    """A code panel discovered while preparing the PDF."""

    anchor: str
    language: str
    text: str
    filename: str
    chapter_label: str = ""
    chapter_title: str = ""
    continued: bool = False


@dataclass(slots=True)
class Book:
    """A format-neutral book ready for pagination."""

    title: str
    author: str = ""
    subtitle: str = ""
    language: str = "en"
    publisher: str = ""
    metadata: dict[str, str] = field(default_factory=dict)
    chapters: list[Chapter] = field(default_factory=list)
    cover_path: Path | None = None
    copyright_text: str = ""
    source_format: str = ""
    source_path: Path | None = None
    workdir: Path | None = None
    warnings: list[str] = field(default_factory=list)
    code_blocks: list[CodeBlock] = field(default_factory=list)

    def add_warning(self, message: str) -> None:
        if message not in self.warnings:
            self.warnings.append(message)

    def plain_text(self) -> str:
        return "\n\n".join(chapter.text() for chapter in self.chapters)

    def iter_toc(self) -> Iterable[TocEntry]:
        for chapter in self.chapters:
            if not chapter.include_in_toc:
                continue
            yield TocEntry(1, chapter.title, chapter.anchor)
            yield from chapter.toc
