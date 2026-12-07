"""HTML, XHTML and URL ingestion with chapter splitting and asset staging."""

from __future__ import annotations

import re
from pathlib import Path

import httpx
from bs4 import BeautifulSoup, Tag

from ..model import Book, Chapter
from .assets import rewrite_images
from .text import clean_heading, heading_label, norm_space

MATH_CLASS_RE = re.compile(
    r"(?:math|equation|formula|mathml|eqn)(?![a-z])|(?<![a-z])eq(?![a-z])", re.I
)
CODE_CLASS_RE = re.compile(r"(?:^|[-_])(?:code|source|listing|program)(?:$|[-_])", re.I)

CHROME_SELECTORS = (
    "nav",
    "aside",
    "footer",
    "script",
    "style",
    "form",
    "iframe",
    ".sidebar",
    ".sphinxsidebar",
    ".wy-nav-side",
    ".menu-bar",
    ".headerlink",
    "a.header",
    ".md-header",
    ".book-summary",
    ".prev-next",
    ".pagination",
    ".edit-page",
    ".breadcrumb",
    ".site-header",
    ".site-footer",
    ".toc",
    "#toc",
    "[role=navigation]",
)


def _pick_container(soup: BeautifulSoup) -> Tag:
    for selector in (
        "div#mdbook-content main",
        "main",
        "article",
        "div[role=main]",
        "div.document",
        "div.markdown-body",
        "div#content",
        "div.content",
        "div.book",
        "div.chapter",
        "body",
    ):
        el = soup.select_one(selector)
        if el is not None and len(el.get_text(strip=True)) > 20:
            return el
    return soup.body or soup


def _remove_chrome(root: Tag) -> None:
    for selector in CHROME_SELECTORS:
        for el in root.select(selector):
            el.decompose()


def _clean_fragment(root: Tag) -> None:
    for el in list(root.find_all(True)):
        if el.name in ("script", "style", "form", "iframe", "object", "embed"):
            el.decompose()
            continue
        classes = el.get("class", [])
        language_class = el.name == "code" and any(c.startswith("language-") for c in classes)
        math_class = any(MATH_CLASS_RE.search(str(c)) for c in classes)
        keep_class = language_class or math_class
        for attr in ("class", "style", "id"):
            el.attrs.pop(attr, None)
        if keep_class:
            el["class"] = [
                c for c in classes if c.startswith("language-") or MATH_CLASS_RE.search(str(c))
            ]
        for attr in ("width", "height"):
            el.attrs.pop(attr, None)


def _title_and_label(heading: Tag | None, following: Tag | None) -> tuple[str, str]:
    if heading is None:
        return "", ""
    text = clean_heading(heading.get_text(" ", strip=True))
    if (
        re.match(r"^Chapter\s+\d+$", text, re.I)
        and following is not None
        and following.name == "h2"
    ):
        return text.title(), clean_heading(following.get_text(" ", strip=True))
    if (
        re.match(r"^Appendix\s+[A-Z]$", text, re.I)
        and following is not None
        and following.name == "h3"
    ):
        return text.title(), clean_heading(following.get_text(" ", strip=True))
    label, title = heading_label(text)
    if label:
        return label, title
    return "", text


def _fragment_html(nodes: list[Tag]) -> str:
    holder = BeautifulSoup("<div></div>", "lxml").div
    for node in nodes:
        holder.append(node.extract())
    _clean_fragment(holder)
    return holder.decode_contents().strip()


def chapters_from_soup(soup: BeautifulSoup, fallback_title: str, source: str = "") -> list[Chapter]:
    """Split a document at its top-level h1 (or h2) headings."""
    container = _pick_container(soup)
    _remove_chrome(container)
    children = [el for el in container.find_all(recursive=False) if isinstance(el, Tag)]

    starts = [i for i, el in enumerate(children) if el.name == "h1"]
    if not starts:
        starts = [i for i, el in enumerate(children) if el.name == "h2"]
    if not starts:
        text = norm_space(container.get_text(" ", strip=True))
        if not text:
            return []
        html = _fragment_html(list(children) or [container])
        return [Chapter(title=fallback_title, html=html, source=source)]

    chapters: list[Chapter] = []
    prefix = children[: starts[0]]
    prefix_text = norm_space(" ".join(el.get_text(" ", strip=True) for el in prefix))
    if prefix_text:
        chapters.append(
            Chapter(
                title="Front Matter",
                html=_fragment_html(prefix),
                source=source,
            )
        )

    for si, start in enumerate(starts):
        end = starts[si + 1] if si + 1 < len(starts) else len(children)
        segment = children[start:end]
        heading = segment[0]
        following = segment[1] if len(segment) > 1 and segment[1].name in ("h2", "h3") else None
        label, title = _title_and_label(heading, following)
        consumed = 2 if following is not None and label.startswith(("Chapter", "Appendix")) else 1
        if si == 0 and not label and not title:
            title = fallback_title
        title = title or fallback_title
        html = _fragment_html(segment[consumed:])
        if html:
            chapters.append(Chapter(title=title, label=label, html=html, source=source))
    return chapters


def _read_path(
    path: Path,
    workdir: Path,
    *,
    title: str = "",
    author: str = "",
    cover: Path | None = None,
    used: set[str] | None = None,
) -> Book:
    html = path.read_text(encoding="utf-8", errors="replace")
    soup = BeautifulSoup(html, "lxml")
    assets_dir = workdir / "assets"
    rewrite_images(soup, path.parent, assets_dir, used=used)
    fallback = title or norm_space(
        (soup.find("title").get_text() if soup.find("title") else "") or path.stem
    )
    chapters = chapters_from_soup(soup, fallback, str(path))
    book = Book(
        title=title or fallback,
        author=author,
        chapters=chapters,
        source_format="html",
        source_path=path,
        workdir=workdir,
    )
    if cover and cover.exists():
        book.cover_path = cover
    else:
        for candidate in ("cover.jpg", "cover.png", "cover.jpeg", "cover.webp"):
            if (path.parent / candidate).exists():
                book.cover_path = path.parent / candidate
                break
    return book


def read_html(
    source: Path | str,
    workdir: Path,
    *,
    title: str = "",
    author: str = "",
    cover: Path | None = None,
    max_pages: int = 200,
) -> Book:
    workdir.mkdir(parents=True, exist_ok=True)
    if isinstance(source, str) and source.startswith(("http://", "https://")):
        with httpx.Client(follow_redirects=True, timeout=30) as client:
            response = client.get(source)
            response.raise_for_status()
            soup = BeautifulSoup(response.text, "lxml")
            assets_dir = workdir / "assets"
            rewrite_images(soup, Path("."), assets_dir, page_url=source, client=client)
            fallback = title or norm_space(
                (soup.find("title").get_text() if soup.find("title") else "")
                or source.rstrip("/").rsplit("/", 1)[-1]
            )
            chapters = chapters_from_soup(soup, fallback, source)
            return Book(
                title=title or fallback,
                author=author,
                chapters=chapters,
                source_format="html",
                workdir=workdir,
            )

    path = Path(source)
    if path.is_file():
        return _read_path(path, workdir, title=title, author=author, cover=cover)

    files = sorted(
        p
        for p in path.rglob("*")
        if p.suffix.lower() in {".html", ".htm", ".xhtml"} and p.is_file()
    )
    if not files:
        raise ValueError(f"no HTML files found under {path}")
    files = files[:max_pages]
    book = Book(
        title=title or path.name,
        author=author,
        source_format="html",
        source_path=path,
        workdir=workdir,
    )
    used: set[str] = set()
    for f in files:
        part = _read_path(f, workdir, title=title, author=author, used=used)
        book.chapters.extend(part.chapters)
        if not book.cover_path and part.cover_path:
            book.cover_path = part.cover_path
    if not book.title:
        book.title = path.name
    return book
