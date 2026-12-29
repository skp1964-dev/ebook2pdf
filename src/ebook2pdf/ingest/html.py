"""HTML, XHTML and URL ingestion with chapter splitting and asset staging."""

from __future__ import annotations

import re
from pathlib import Path

from bs4 import BeautifulSoup, Tag

from ..model import Book, Chapter
from ..net import PoliteClient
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
    text = _heading_text(heading)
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
    numeric = re.match(r"^(\d+)\s+(.+)$", text)
    if numeric:
        return f"Chapter {numeric.group(1)}", clean_heading(numeric.group(2))
    part = re.match(r"^Part\s+(\d+)\s*[:\-—.]?\s*(.*)$", text, re.I)
    if part and part.group(2):
        return f"Part {part.group(1)}", clean_heading(part.group(2))
    return "", text


def _fragment_html(nodes: list[Tag]) -> str:
    holder = BeautifulSoup("<div></div>", "lxml").div
    for node in nodes:
        holder.append(node.extract())
    _clean_fragment(holder)
    return holder.decode_contents().strip()


ROLE_SKIP = {"titlepage", "copyright-page", "toc", "colophon"}
ROLE_NO_UNTITLED = {"dedication", "contributors", "acknowledgments", "preface", "foreword", "index"}
ROLE_TOC = {
    "chapter",
    "part",
    "appendix",
    "preface",
    "foreword",
    "introduction",
    "prologue",
    "epilogue",
    "afterword",
}
HEADING_LABEL_CLASS_RE = re.compile(r"(?:chapnum|chapter[-_]?number|chapternumber)", re.I)
HEADING_TITLE_CLASS_RE = re.compile(r"(?:chaptitle|chapter[-_]?title|chaptertitle)", re.I)


def document_role(soup: BeautifulSoup, source: str = "", *, infer_from_name: bool = False) -> str:
    """Return the primary EPUB/HTML role for a spine document."""
    roles: list[str] = []
    candidates = []
    if soup.body is not None:
        candidates.append(soup.body)
    candidates.extend(soup.find_all(["section", "article"]))
    for node in candidates:
        for key in ("epub:type", "{http://www.idpf.org/2007/ops}type", "role"):
            value = node.get(key)
            if not value:
                continue
            for token in str(value).split():
                token = token.lower()
                if token.startswith("doc-"):
                    token = token[4:]
                if token not in roles:
                    roles.append(token)
    for role in (
        "titlepage",
        "copyright-page",
        "colophon",
        "chapter",
        "part",
        "appendix",
        "preface",
        "foreword",
        "introduction",
        "prologue",
        "epilogue",
        "afterword",
        "dedication",
        "contributors",
        "acknowledgments",
        "toc",
        "index",
    ):
        if role in roles:
            return role
    if infer_from_name and source:
        stem = Path(source).stem.lower()
        if stem in {"copyright", "copyright-page"} or "copyright" in stem:
            return "copyright-page"
        if stem in {"title", "titlepage"}:
            return "titlepage"
        if stem in {"toc", "contents"} or stem.endswith("contents"):
            return "toc"
        if "dedication" in stem:
            return "dedication"
        if "acknowledg" in stem:
            return "acknowledgments"
        if "preface" in stem:
            return "preface"
        if stem == "index":
            return "index"
    return ""


def _heading_text(heading: Tag) -> str:
    generic = clean_heading(heading.get_text(" ", strip=True))
    label = heading.find(class_=HEADING_LABEL_CLASS_RE)
    title = heading.find(class_=HEADING_TITLE_CLASS_RE)
    if label is not None and title is not None:
        text = clean_heading(
            " ".join(
                [
                    label.get_text(" ", strip=True),
                    title.get_text("", strip=True),
                ]
            )
        )
    elif title is not None:
        title_text = title.get_text("", strip=True)
        # A merged title span may contain only the label ("appendix B");
        # keep the full heading text when the span is just its prefix.
        text = generic if generic and title_text.lower() in generic.lower() else title_text
    else:
        text = generic
    # PDF/EPUB converters sometimes split a word into adjacent spans, e.g.
    # "C HAPTER 1".  Rejoin a single capital followed by a capitalised word.
    return re.sub(r"\b([A-Z])\s+([A-Z]{2,})\b", r"\1\2", text)


def is_spurious_front_title(title: str) -> bool:
    text = title.strip()
    return bool(
        re.fullmatch(
            r"(?:(?:brief\s+)?(?:table\s+of\s+)?contents|da?isclaimer)"
            r"(?:\s*\([^)]*\))?",
            text,
            re.I,
        )
    )


def is_toc_worthy(title: str, label: str, role: str) -> bool:
    if role:
        return role in ROLE_TOC
    if label:
        return True
    text = title.strip()
    if re.match(r"^(?:chapter|part|appendix)\b", text, re.I):
        return True
    return bool(re.match(r"^\d+(?:\.\d+)*[.)]?\s+\S", text))


def _title_from_blocks(container: Tag) -> tuple[str, str, list[Tag]]:
    """Recover a removed chapter title from the first title-like paragraphs."""
    blocks = [
        node
        for node in container.find_all(["p", "h2", "h3"])
        if norm_space(node.get_text(" ", strip=True))
    ]
    if not blocks:
        return "", "", []
    first = blocks[0]
    text = norm_space(first.get_text(" ", strip=True))
    match = re.match(
        r"^(Chapter|Appendix|Part)\s+([0-9A-Z]+)\s*(?:[:\-—.]\s*)?(.*)$",
        text,
        re.I,
    )
    if match is None:
        return "", "", []
    kind, number, rest = match.groups()
    label = f"{kind.title()} {number.upper() if kind.lower() == 'appendix' else number}"
    title = clean_heading(rest)
    used = [first]
    if not title and len(blocks) > 1:
        candidate = blocks[1]
        candidate_text = norm_space(candidate.get_text(" ", strip=True))
        if candidate_text and len(candidate_text) < 160:
            title = clean_heading(candidate_text)
            used.append(candidate)
    return label, title, used if title else []


def chapter_from_web_page(
    soup: BeautifulSoup,
    fallback_title: str,
    source: str = "",
    *,
    role: str = "",
) -> Chapter | None:
    """Keep a fetched HTML page as one chapter, preserving its section headings."""
    container = _pick_container(soup)
    _remove_chrome(container)
    if role in ROLE_SKIP:
        return None

    heading = next(
        (
            item
            for item in container.find_all(["h1", "h2"])
            if norm_space(item.get_text(" ", strip=True))
        ),
        None,
    )
    label = ""
    title = ""
    if heading is not None:
        text = norm_space(heading.get_text(" ", strip=True))
        following = None
        if re.fullmatch(r"Chapter\s+\d+|Appendix\s+[A-Z]", text, re.I):
            following = heading.find_next(["h2", "h3"])
        label, title = _title_and_label(heading, following)
        heading_parent = heading.parent
        heading.extract()
        if following is not None and label.startswith(("Chapter", "Appendix")):
            following.extract()
        if (
            isinstance(heading_parent, Tag)
            and not norm_space(heading_parent.get_text(" ", strip=True))
            and not heading_parent.find(["img", "svg", "table", "pre", "code"])
        ):
            heading_parent.decompose()

    if not title:
        title_tag = soup.find("title")
        title = norm_space(title_tag.get_text(" ", strip=True)) if title_tag else ""
        if title:
            title = re.split(r"\s+(?:[|—–]|-)\s+", title, maxsplit=1)[0]
            title = clean_heading(title)
    title = title or fallback_title
    if not title or is_spurious_front_title(title):
        return None

    children = [el for el in container.find_all(recursive=False) if isinstance(el, Tag)]
    content = _fragment_html(children or [container])
    if not content:
        return None
    return Chapter(
        title=title,
        label=label,
        html=content,
        source=source,
        include_in_toc=True,
    )


def chapters_from_soup(
    soup: BeautifulSoup,
    fallback_title: str,
    source: str = "",
    *,
    role: str = "",
    allow_untitled: bool = True,
    use_fallback_title: bool = True,
) -> list[Chapter]:
    """Split a document at its top-level h1 (or h2) headings.

    Nested chapter sections (common in EPUB 3) are handled by finding the first
    real heading recursively.  Synthetic/untitled sections are skipped for
    EPUBs unless the caller explicitly allows them.
    """
    container = _pick_container(soup)
    _remove_chrome(container)
    if role in ROLE_SKIP:
        return []
    include_in_toc = role in ROLE_TOC if role else True
    children = [el for el in container.find_all(recursive=False) if isinstance(el, Tag)]

    starts = [i for i, el in enumerate(children) if el.name == "h1"]
    if not starts:
        starts = [i for i, el in enumerate(children) if el.name == "h2"]

    if not starts:
        heading = container.find("h1") or container.find("h2")
        if heading is not None:
            label, title = _title_and_label(heading, None)
            heading.extract()
            if not title:
                extra_label, extra_title, extra_nodes = _title_from_blocks(container)
                if extra_title:
                    label = extra_label or label
                    title = extra_title
                    for node in extra_nodes:
                        node.extract()
            html = _fragment_html(list(children) or [container])
            if not title:
                title = fallback_title if use_fallback_title and allow_untitled else ""
            if not title and role in ROLE_NO_UNTITLED:
                return []
            if is_spurious_front_title(title):
                return []
            if not html:
                return []
            return [
                Chapter(
                    title=title,
                    label=label,
                    html=html,
                    source=source,
                    include_in_toc=include_in_toc and is_toc_worthy(title, label, role),
                )
            ]
        if not allow_untitled or role in ROLE_NO_UNTITLED:
            return []
        text = norm_space(container.get_text(" ", strip=True))
        if not text:
            return []
        html = _fragment_html(list(children) or [container])
        title = fallback_title if use_fallback_title and allow_untitled else ""
        return [
            Chapter(
                title=title,
                html=html,
                source=source,
                include_in_toc=include_in_toc and bool(title),
            )
        ]

    chapters: list[Chapter] = []
    prefix = children[: starts[0]]
    prefix_text = norm_space(" ".join(el.get_text(" ", strip=True) for el in prefix))
    if prefix_text and allow_untitled:
        chapters.append(
            Chapter(
                title="Front Matter",
                html=_fragment_html(prefix),
                source=source,
                include_in_toc=False,
            )
        )

    for si, start in enumerate(starts):
        end = starts[si + 1] if si + 1 < len(starts) else len(children)
        segment = children[start:end]
        heading = segment[0]
        following = segment[1] if len(segment) > 1 and segment[1].name in ("h2", "h3") else None
        label, title = _title_and_label(heading, following)
        consumed = 2 if following is not None and label.startswith(("Chapter", "Appendix")) else 1
        if not title:
            title = fallback_title if use_fallback_title and allow_untitled else ""
        if not title and role in ROLE_NO_UNTITLED:
            continue
        if is_spurious_front_title(title):
            continue
        html = _fragment_html(segment[consumed:])
        if html:
            chapters.append(
                Chapter(
                    title=title,
                    label=label,
                    html=html,
                    source=source,
                    include_in_toc=include_in_toc and is_toc_worthy(title, label, role),
                )
            )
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
    chapters = chapters_from_soup(soup, fallback, str(path), role=document_role(soup))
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
        with PoliteClient() as polite:
            response = polite.get(source)
            soup = BeautifulSoup(response.text, "lxml")
            assets_dir = workdir / "assets"
            rewrite_images(soup, Path("."), assets_dir, page_url=source, client=polite.http)
            fallback = title or norm_space(
                (soup.find("title").get_text() if soup.find("title") else "")
                or source.rstrip("/").rsplit("/", 1)[-1]
            )
            chapters = chapters_from_soup(soup, fallback, source, role=document_role(soup))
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
