"""Fetch web documents -- pages, docs sites, online books -- into local books.

Three targets are covered with one engine: a single URL becomes a one-chapter
book, a docs site is walked breadth-first from its index (framework-aware
ordering tries mdBook, Docusaurus and Sphinx structures before falling back to
discovery order), and an online book source keeps the reading order it
declares.  Every fetch is polite by default: a descriptive User-Agent,
robots.txt honoured when present, spacing that follows the site's own
``Crawl-delay``, and backoff on rate-limit responses.

Extraction reuses the HTML ingestion machinery -- :func:`chapters_from_soup`
and :func:`document_role` -- so the fetched book is exactly the book the PDF
pipeline would have produced from an equivalent file.

The optional aggressive mode broadens discovery and uses an available model
only to rank links already observed on the site; request policy and crawl
limits remain deterministic.
"""

from __future__ import annotations

import json
import re
import shutil
import tempfile
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urldefrag, urljoin, urlparse

from bs4 import BeautifulSoup

from .errors import Ebook2PDFError, FetchError
from .exporters import (
    OutputFormat,
    resolve_output_format,
    write_epub,
    write_export,
    write_single_html,
)
from .ingest.assets import rewrite_images
from .ingest.html import chapter_from_web_page, document_role
from .ingest.text import norm_space
from .llm import LLMClient
from .model import Book
from .net import DEFAULT_DELAY_SECONDS, SKIP_SCHEMES, PoliteClient
from .progress import STAGE_FETCH, ProgressCallback, emit
from .style_detect import detect_style

if TYPE_CHECKING:
    from .pipeline import ConvertOptions

MAX_AGGRESSIVE_PAGES = 200
MAX_AGGRESSIVE_DEPTH = 8
LinkRanker = Callable[[str, list[str]], list[str]]


@dataclass(slots=True)
class FetchOutput:
    output: Path
    chapters: int
    pages: int | None = None


class _LLMLinkRanker:
    """Prioritize observed, safe links without allowing the model to invent URLs."""

    _SYSTEM = (
        "You rank links for a user-requested public documentation/book crawl. "
        "Return only a JSON array of integer candidate indexes, in priority order. "
        "Choose only supplied indexes; do not invent URLs or suggest bypassing site policy. "
        "Prioritize chapters, guides, reference pages, and table-of-contents links."
    )
    _MAX_CALLS = 8

    def __init__(self) -> None:
        self.client = LLMClient()
        try:
            self.available = self.client.status().reachable
        except Exception:
            self.available = False
        self._calls_remaining = self._MAX_CALLS

    def __call__(self, _page_url: str, links: list[str]) -> list[str]:
        if not self.available or self._calls_remaining < 1 or len(links) < 2:
            return links

        # Do not send query values or embedded credentials to the model. Those
        # URLs remain in their original deterministic order after ranked links.
        safe: list[tuple[int, str]] = []
        for index, link in enumerate(links[:50]):
            parts = urlparse(link)
            if parts.query or parts.username or parts.password:
                continue
            path = parts.path or "/"
            if len(path) <= 300:
                safe.append((index, path))
        if len(safe) < 2:
            return links

        prompt = json.dumps(
            [{"index": index, "path": path} for index, path in safe],
            ensure_ascii=False,
        )
        try:
            self._calls_remaining -= 1
            response = self.client.chat(self._SYSTEM, prompt, timeout=20)
            match = re.search(r"\[[\s\S]*\]", response)
            if match is None:
                return links
            choices = json.loads(match.group())
        except (Ebook2PDFError, ValueError, TypeError, KeyError, IndexError):
            self.available = False
            return links
        except Exception:
            self.available = False
            return links

        allowed = {index for index, _ in safe}
        ranked_indices: list[int] = []
        if isinstance(choices, list):
            for value in choices:
                if isinstance(value, int) and not isinstance(value, bool):
                    if value in allowed and value not in ranked_indices:
                        ranked_indices.append(value)
        ranked = [links[index] for index in ranked_indices]
        return ranked + [link for link in links if link not in ranked]


def fetch_target_path(
    url: str,
    output_format: OutputFormat | str,
    output_dir: Path | None = None,
) -> Path:
    """Build a safe default output path for a fetched URL."""
    resolved = resolve_output_format(None, output_format)
    name = Path(urlparse(url).path).name or "book"
    stem = Path(name).stem or "book"
    stem = re.sub(r"[^\w.-]+", "-", stem, flags=re.UNICODE).strip(".-_") or "book"
    return (output_dir or Path.cwd()) / f"{stem}{resolved.suffix}"


def _clean_url(url: str) -> str:
    """Drop the fragment so the same page is not fetched twice."""
    return urldefrag(url).url


def _same_host(left: str, right: str) -> bool:
    return urlparse(left).netloc == urlparse(right).netloc


def _check_response_scope(response, requested_url: str, root_url: str, prefix: str) -> None:
    """Reject final redirect URLs outside the crawl's host/path boundary."""
    final_url = str(getattr(response, "url", requested_url))
    parts = urlparse(final_url)
    if (
        parts.scheme not in {"http", "https"}
        or not _same_host(root_url, final_url)
        or not parts.path.startswith(prefix)
    ):
        raise FetchError("server redirect left the crawl's starting host/path scope")


def _url_prefix(url: str) -> str:
    """The path segment a docs-site walk must stay under (``/`` when bare)."""
    parts = urlparse(url)
    path = parts.path
    if not path or path.endswith("/"):
        return path or "/"
    return path.rsplit("/", 1)[0] + "/"


def _extract_links(page: str, base_url: str, prefix: str) -> list[str]:
    """Content-order hrefs on a page, filtered to fetchable same-host URLs."""
    soup = BeautifulSoup(page, "lxml")
    links: list[str] = []
    for anchor in soup.find_all("a", href=True):
        href = str(anchor["href"]).strip()
        if not href or urlparse(href).scheme in SKIP_SCHEMES:
            continue
        candidate = _clean_url(urljoin(base_url, href))
        parts = urlparse(candidate)
        if parts.scheme not in {"http", "https"}:
            continue
        if not _same_host(base_url, candidate):
            continue
        if not parts.path.startswith(prefix):
            continue
        links.append(candidate)
    return links


def discover_pages(
    client: PoliteClient,
    url: str,
    *,
    max_pages: int = 80,
    depth: int = 4,
    on_progress: ProgressCallback | None = None,
    rank_links: LinkRanker | None = None,
    initial_html: str | None = None,
    page_cache: dict[str, str] | None = None,
) -> list[str]:
    """Walk a docs site breadth-first and return its pages in visit order."""
    root = _clean_url(url)
    prefix = _url_prefix(root)
    seen: set[str] = {root}
    order: list[str] = []
    queue: deque[tuple[str, int]] = deque([(root, 0)])
    while queue and len(order) < max_pages:
        current, level = queue.popleft()
        order.append(current)
        emit(
            on_progress,
            STAGE_FETCH,
            detail=f"discovered {len(order)} of {max_pages} pages",
        )
        if level >= depth or len(order) >= max_pages:
            continue
        if current == root and initial_html is not None:
            page_html = initial_html
        else:
            try:
                response = client.get(current)
            except FetchError:
                continue
            _check_response_scope(response, current, root, prefix)
            if "text/html" not in response.headers.get("content-type", ""):
                continue
            page_html = response.text
        if page_cache is not None:
            page_cache[current] = page_html
        links = _extract_links(page_html, current, prefix)
        if rank_links is not None:
            try:
                preferred = rank_links(current, links)
                links = [link for link in preferred if link in links] + [
                    link for link in links if link not in preferred
                ]
            except Exception:
                # Optional ranking must never break the deterministic crawler.
                pass
        for link in links:
            if link in seen:
                continue
            seen.add(link)
            queue.append((link, level + 1))
    return order


def _ordered_index_links(page: str, base_url: str) -> list[str]:
    """The reading order a docs framework declares, when it declares one."""
    soup = BeautifulSoup(page, "lxml")
    patterns = (
        "nav.md-book__links a[href]",  # mdBook
        "aside.tokyo-nav a[href]",  # Docusaurus sidebar
        "div.sphinxsidebar a[href]",  # Sphinx sidebar
        "div.toctree-wrapper li.toctree-l1 > a[href]",  # Sphinx toctree
    )
    for pattern in patterns:
        found = soup.select(pattern)
        if len(found) >= 2:
            return [_clean_url(urljoin(base_url, str(a["href"]))) for a in found]
    return []


def fetch_book(
    url: str,
    *,
    title: str | None = None,
    author: str | None = None,
    max_pages: int = 80,
    depth: int = 4,
    delay: float = DEFAULT_DELAY_SECONDS,
    user_agent: str | None = None,
    follow_robots: bool = True,
    aggressive: bool = False,
    on_progress: ProgressCallback | None = None,
) -> tuple[Book, Path]:
    """Fetch a web document into a :class:`Book` plus its staged asset dir.

    A single URL yields a one-chapter book.  A site is walked breadth-first;
    its framework's declared reading order wins when it can be found, and the
    walk order is the fallback.  Images are downloaded as they are found and
    staged in a fresh directory the caller owns.
    """
    if aggressive and max_pages > MAX_AGGRESSIVE_PAGES:
        raise FetchError(f"aggressive mode is capped at {MAX_AGGRESSIVE_PAGES} pages")
    if aggressive and depth > MAX_AGGRESSIVE_DEPTH:
        raise FetchError(f"aggressive mode is capped at depth {MAX_AGGRESSIVE_DEPTH}")
    if aggressive:
        if not follow_robots:
            raise FetchError("aggressive mode always honors robots.txt")
        # Aggressive means broader discovery and model-assisted prioritization,
        # not faster requests. Preserve at least the normal request spacing.
        delay = max(delay, DEFAULT_DELAY_SECONDS)
    ranker = _LLMLinkRanker() if aggressive else None
    if ranker is not None and not ranker.available:
        emit(on_progress, STAGE_FETCH, detail="LLM unavailable; using bounded polite link order")
        ranker = None

    assets = Path(tempfile.mkdtemp(prefix="ebook2pdf-fetch-"))
    client = PoliteClient(user_agent=user_agent, delay=delay, follow_robots=follow_robots)
    try:
        return _fetch_with_client(
            client,
            url,
            assets,
            title=title,
            author=author,
            max_pages=max_pages,
            depth=depth,
            aggressive=aggressive,
            rank_links=ranker,
            on_progress=on_progress,
        )
    except Exception:
        shutil.rmtree(assets, ignore_errors=True)
        raise
    finally:
        client.close()


def _fetch_with_client(
    client: PoliteClient,
    url: str,
    assets: Path,
    *,
    title: str | None,
    author: str | None,
    max_pages: int,
    depth: int,
    aggressive: bool,
    rank_links: LinkRanker | None,
    on_progress: ProgressCallback | None,
) -> tuple[Book, Path]:
    root = _clean_url(url)
    prefix = _url_prefix(root)
    emit(on_progress, STAGE_FETCH, detail=f"fetching {root}", started=True)
    try:
        response = client.get(root)
    except FetchError as error:
        raise FetchError(f"could not fetch {root}: {error}") from error
    _check_response_scope(response, root, root, prefix)
    root_html = response.text
    declared = [
        link
        for link in _ordered_index_links(root_html, root)
        if urlparse(link).scheme in {"http", "https"}
        and _same_host(root, link)
        and urlparse(link).path.startswith(prefix)
    ]
    single = _looks_single(root_html, root, declared)

    pages: list[tuple[str, str]] = [(root, root_html)]
    if not single:
        if len(declared) >= 2 and not aggressive:
            pages = [
                (
                    page_url,
                    _fetch_html(client, page_url, scope_root=root, scope_prefix=prefix),
                )
                for page_url in list(dict.fromkeys(declared))[:max_pages]
            ]
        else:
            page_cache = {root: root_html}
            order = discover_pages(
                client,
                root,
                max_pages=max_pages,
                depth=depth,
                on_progress=on_progress,
                rank_links=rank_links,
                initial_html=root_html,
                page_cache=page_cache,
            )
            pages = [
                (
                    page_url,
                    page_cache.get(page_url) or _fetch_html(client, page_url),
                )
                for page_url in order
            ]

    book = Book(
        title=norm_space(title or _derive_title(root_html) or urlparse(root).netloc),
        author=author or "",
        chapters=[],
        source_format="html",
        workdir=assets,
    )
    used: set[str] = set()
    for index, (page_url, page_html) in enumerate(pages, start=1):
        if not page_html:
            continue
        soup = BeautifulSoup(page_html, "lxml")
        chapter = chapter_from_web_page(
            soup,
            f"Chapter {index}",
            page_url,
            role=document_role(soup, page_url),
        )
        if chapter is None:
            continue
        content = BeautifulSoup(chapter.html, "lxml")
        rewrite_images(
            content,
            assets,
            assets,
            page_url=page_url,
            client=client.http,
            used=used,
        )
        chapter.html = content.body.decode_contents() if content.body else content.decode_contents()
        book.chapters.append(chapter)
        emit(on_progress, STAGE_FETCH, detail=f"fetched {page_url}")
    if not book.chapters:
        raise FetchError(f"no readable content found at {root}")
    return book, assets


def _fetch_html(
    client: PoliteClient,
    url: str,
    *,
    scope_root: str | None = None,
    scope_prefix: str | None = None,
) -> str:
    try:
        response = client.get(url)
    except FetchError:
        return ""
    if scope_root is not None and scope_prefix is not None:
        _check_response_scope(response, url, scope_root, scope_prefix)
    content_type = response.headers.get("content-type", "")
    if "text/html" not in content_type:
        return ""
    return response.text


def _looks_single(page_html: str, root_url: str, declared: list[str]) -> bool:
    """A standalone article, not a site: no framework nav and no internal
    links to other pages on the same host.  A bare ``.html`` file URL is
    *not* treated as single by default -- an index page like
    ``index.html`` may link to other chapters of a multi-page book, and
    those links are what decide single vs multi-page."""
    if len(declared) >= 2:
        return False
    soup = BeautifulSoup(page_html, "lxml")
    if len(soup.find_all(["h1", "h2"])) != 1:
        return False
    internal = [
        href
        for a in soup.find_all("a", href=True)
        if (href := str(a["href"]).strip())
        and _same_host(root_url, urljoin(root_url, href))
        and urlparse(urljoin(root_url, href)).scheme in {"http", "https"}
    ]
    return not internal


def _derive_title(page: str) -> str:
    soup = BeautifulSoup(page, "lxml")
    title = norm_space(soup.title.get_text(" ", strip=True)) if soup.title else ""
    if title:
        cleaned = re.split(r"\s+(?:[|—–]|-)\s+", title, maxsplit=1)[0]
        if cleaned:
            return cleaned
    for selector in ("main h1", "article h1", '[role="main"] h1', "h1", "h2"):
        heading = soup.select_one(selector)
        if heading and (text := norm_space(heading.get_text(" ", strip=True))):
            return text
    return ""


def fetch_to_pdf(
    url: str,
    output: Path | None,
    options,
    *,
    title: str | None = None,
    author: str | None = None,
    max_pages: int = 80,
    depth: int = 4,
    delay: float = DEFAULT_DELAY_SECONDS,
    user_agent: str | None = None,
    follow_robots: bool = True,
    aggressive: bool = False,
    on_progress: ProgressCallback | None = None,
):
    """Fetch, then run the fetched book through the existing PDF pipeline."""
    from .pipeline import convert
    from .progress import emit

    book, assets = fetch_book(
        url,
        title=title,
        author=author,
        max_pages=max_pages,
        depth=depth,
        delay=delay,
        user_agent=user_agent,
        follow_robots=follow_robots,
        aggressive=aggressive,
        on_progress=on_progress,
    )
    try:
        with tempfile.TemporaryDirectory(prefix="ebook2pdf-fetch-pdf-") as temp:
            epub_path = write_epub(book, assets, Path(temp) / "web-source.epub")
            emit(on_progress, STAGE_FETCH, detail="rendering PDF")
            return convert(epub_path, output, options, progress=on_progress)
    finally:
        shutil.rmtree(assets, ignore_errors=True)


def fetch_to_output(
    url: str,
    output: Path,
    output_format: OutputFormat | str,
    *,
    options: ConvertOptions | None = None,
    title: str | None = None,
    author: str | None = None,
    max_pages: int = 80,
    depth: int = 4,
    delay: float = DEFAULT_DELAY_SECONDS,
    user_agent: str | None = None,
    follow_robots: bool = True,
    aggressive: bool = False,
    on_progress: ProgressCallback | None = None,
) -> FetchOutput:
    """Fetch a site and write it in any supported final format."""
    resolved = resolve_output_format(output, output_format)
    if resolved is OutputFormat.PDF:
        from .pipeline import ConvertOptions

        converted = fetch_to_pdf(
            url,
            output,
            options if options is not None else ConvertOptions(),
            title=title,
            author=author,
            max_pages=max_pages,
            depth=depth,
            delay=delay,
            user_agent=user_agent,
            follow_robots=follow_robots,
            aggressive=aggressive,
            on_progress=on_progress,
        )
        return FetchOutput(
            converted.output,
            len(converted.book.chapters),
            converted.render.pages if converted.render is not None else 0,
        )

    book, assets = fetch_book(
        url,
        title=title,
        author=author,
        max_pages=max_pages,
        depth=depth,
        delay=delay,
        user_agent=user_agent,
        follow_robots=follow_robots,
        aggressive=aggressive,
        on_progress=on_progress,
    )
    try:
        style = (options.style if options is not None else None) or detect_style(book)
        write_export(book, output, resolved, assets_dir=assets, style=style)
    finally:
        shutil.rmtree(assets, ignore_errors=True)
    return FetchOutput(output, len(book.chapters))


__all__ = [
    "FetchOutput",
    "PoliteClient",
    "discover_pages",
    "fetch_book",
    "fetch_target_path",
    "fetch_to_output",
    "fetch_to_pdf",
    "write_epub",
    "write_single_html",
]
