"""Shared helpers for source-oriented book exporters."""

from __future__ import annotations

import re
import shutil
from collections.abc import Callable, Mapping
from pathlib import Path
from urllib.parse import unquote, urlparse

from bs4 import BeautifulSoup, NavigableString, Tag

from ..config import DEFAULT_BODY_ALIGNMENT, Style
from ..model import Book, Chapter

BlockHandler = Callable[[Tag], "str | None"]

BODY_ALIGNMENT_CSS = f"""body {{ text-align: {DEFAULT_BODY_ALIGNMENT}; }}
h1, h2, h3, h4, h5, h6, figcaption, pre, code {{ text-align: left; }}"""

# Title-page alignment rule shared by the exporters: O'Reilly and Rheinwerk
# set their title pages left; every other style centers.
LEFT_TITLE_STYLES = frozenset({Style.OREILLY, Style.RHEINWERK})


def title_is_left(style: Style | None) -> bool:
    """True when the selected style left-aligns the title page."""
    return style in LEFT_TITLE_STYLES


def chapter_heading(chapter: Chapter) -> str:
    """Return a chapter title with its label, without duplicating a label."""
    title = chapter.title.strip()
    label = chapter.label.strip()
    if not label or title.casefold().startswith(label.casefold()):
        return title or label
    return f"{label}: {title}" if title else label


def html_body(fragment: str) -> Tag | BeautifulSoup:
    """Parse one sanitized chapter fragment and return its body/container."""
    soup = BeautifulSoup(fragment, "lxml")
    return soup.body or soup


def direct_tags(node: Tag | BeautifulSoup):
    """Yield direct element children, skipping whitespace-only text nodes."""
    for child in node.children:
        if isinstance(child, Tag):
            yield child


def walk_blocks(
    node: Tag | BeautifulSoup,
    handlers: Mapping[str, BlockHandler],
    *,
    on_text: Callable[[NavigableString], str | None] | None = None,
    skip_tags: frozenset[str] = frozenset(),
    join_unhandled: bool = False,
) -> list[str]:
    """Walk a sanitized chapter fragment, dispatching elements to handlers.

    Each element child whose lowercased tag name appears in ``handlers`` is
    passed to that callable; a non-empty string it returns is collected into
    the result list (imperative DOCX/ODT handlers emit into a document and
    return ``None``).  Tags listed in ``skip_tags`` are dropped.  Any other
    tag recurses into its children: with ``join_unhandled`` the children's
    results are joined with newlines into one string (the source-exporter
    convention for nested containers), otherwise they are collected
    individually.  Text nodes go to ``on_text`` when given, and are ignored
    otherwise.
    """
    results: list[str] = []
    for child in node.children:
        if isinstance(child, NavigableString):
            if on_text is not None:
                value = on_text(child)
                if value:
                    results.append(value)
            continue
        if not isinstance(child, Tag):
            continue
        name = child.name.lower()
        if name in skip_tags:
            continue
        handler = handlers.get(name)
        if handler is not None:
            value = handler(child)
            if value:
                results.append(value)
        elif join_unhandled:
            joined = "\n".join(
                value
                for value in walk_blocks(
                    child,
                    handlers,
                    on_text=on_text,
                    skip_tags=skip_tags,
                    join_unhandled=True,
                )
                if value.strip()
            )
            if joined:
                results.append(joined)
        else:
            results.extend(walk_blocks(child, handlers, on_text=on_text, skip_tags=skip_tags))
    return results


def find_asset(book: Book, src: str, assets_dir: Path | None = None) -> Path | None:
    """Resolve an ingested image path without allowing it to escape its staging roots."""
    parsed = urlparse(src.strip())
    if parsed.scheme or not parsed.path:
        return None
    relative = Path(unquote(parsed.path))
    roots = [root for root in (assets_dir, book.workdir) if root is not None]
    seen: set[Path] = set()
    for root in roots:
        resolved_root = root.resolve()
        candidates = (resolved_root / relative, resolved_root / relative.name)
        for candidate in candidates:
            resolved = candidate.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            try:
                resolved.relative_to(resolved_root)
            except ValueError:
                continue
            if resolved.is_file():
                return resolved
    return None


def safe_stem(name: str, fallback: str = "asset") -> str:
    """Make a filesystem-safe basename while retaining a useful extension."""
    stem = Path(name).stem or fallback
    suffix = Path(name).suffix.lower()
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._-") or fallback
    return f"{stem}{suffix}"


class AssetCollector:
    """Copy referenced assets beside a generated source document."""

    def __init__(self, book: Book, output: Path, assets_dir: Path | None = None) -> None:
        self.book = book
        self.output = output
        self.assets_dir = assets_dir
        self.root = output.parent / f"{output.stem}.assets"
        self._copied: dict[tuple[Path, str], str] = {}
        self._counter: dict[str, int] = {}

    def image(self, src: str) -> str | None:
        source = find_asset(self.book, src, self.assets_dir)
        return self._copy(source, "images") if source is not None else None

    def cover(self) -> str | None:
        source = self.book.cover_path
        if source is None or not source.is_file():
            return None
        return self._copy(source.resolve(), "images", preferred=f"cover{source.suffix}")

    def code(self, text: str, extension: str = ".txt") -> str:
        suffix = extension if extension.startswith(".") else f".{extension}"
        name = f"listing-{self._next('code'):03d}{suffix.lower()}"
        target = self.root / "code" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="")
        return target.relative_to(self.output.parent).as_posix()

    def _copy(self, source: Path, group: str, *, preferred: str = "") -> str:
        key = (source.resolve(), group)
        if key in self._copied:
            return self._copied[key]
        index = self._next(group)
        original = safe_stem(preferred or source.name, fallback=f"{group}-{index:03d}")
        suffix = Path(original).suffix
        stem = Path(original).stem
        name = f"{stem}-{index:03d}{suffix}"
        target = self.root / group / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        relative = target.relative_to(self.output.parent).as_posix()
        self._copied[key] = relative
        return relative

    def _next(self, group: str) -> int:
        self._counter[group] = self._counter.get(group, 0) + 1
        return self._counter[group]


def inline_text(node: Tag | BeautifulSoup) -> str:
    """Get a whitespace-normalized text representation of an HTML fragment."""
    return re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip()


def tag_classes(node: Tag) -> list[str]:
    """Normalize the optional HTML class attribute to a list of strings."""
    value = node.get("class")
    if isinstance(value, str):
        return value.split()
    if isinstance(value, list):
        return [str(item) for item in value]
    return []


__all__ = [
    "AssetCollector",
    "BlockHandler",
    "chapter_heading",
    "direct_tags",
    "find_asset",
    "html_body",
    "inline_text",
    "safe_stem",
    "tag_classes",
    "title_is_left",
    "walk_blocks",
]
