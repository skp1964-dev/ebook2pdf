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
"""

from __future__ import annotations

import shutil
import tempfile
from collections import deque
from pathlib import Path
from urllib.parse import urldefrag, urljoin, urlparse

from bs4 import BeautifulSoup

from .errors import FetchError
from .exporters import write_epub, write_single_html
from .ingest.assets import rewrite_images
from .ingest.html import chapters_from_soup, document_role
from .ingest.text import norm_space
from .model import Book
from .net import DEFAULT_DELAY_SECONDS, SKIP_SCHEMES, PoliteClient
from .progress import STAGE_FETCH, ProgressCallback, emit


def _clean_url(url: str) -> str:
    """Drop the fragment so the same page is not fetched twice."""
    return urldefrag(url).url


def _same_host(left: str, right: str) -> bool:
    return urlparse(left).netloc == urlparse(right).netloc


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
        try:
            response = client.get(current)
        except FetchError:
            continue
        if "text/html" not in response.headers.get("content-type", ""):
            continue
        for link in _extract_links(response.text, current, prefix):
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
    on_progress: ProgressCallback | None = None,
) -> tuple[Book, Path]:
    """Fetch a web document into a :class:`Book` plus its staged asset dir.

    A single URL yields a one-chapter book.  A site is walked breadth-first;
    its framework's declared reading order wins when it can be found, and the
    walk order is the fallback.  Images are downloaded as they are found and
    staged in a fresh directory the caller owns.
    """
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
    on_progress: ProgressCallback | None,
) -> tuple[Book, Path]:
    root = _clean_url(url)
    emit(on_progress, STAGE_FETCH, detail=f"fetching {root}", started=True)
    try:
        response = client.get(root)
    except FetchError as error:
        raise FetchError(f"could not fetch {root}: {error}") from error
    root_html = response.text
    declared = _ordered_index_links(root_html, root)
    single = _looks_single(root_html, root, declared)

    pages: list[tuple[str, str]] = [(root, root_html)]
    if not single:
        if len(declared) >= 2:
            pages = [
                (page_url, _fetch_html(client, page_url)) for page_url in dict.fromkeys(declared)
            ]
        else:
            order = discover_pages(
                client,
                root,
                max_pages=max_pages,
                depth=depth,
                on_progress=on_progress,
            )
            pages = [
                (
                    page_url,
                    root_html if page_url == root else _fetch_html(client, page_url),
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
        rewrite_images(
            soup,
            assets,
            assets,
            page_url=page_url,
            client=client.http,
            used=used,
        )
        chapters = chapters_from_soup(
            soup,
            f"Chapter {index}",
            page_url,
            role=document_role(soup, page_url),
        )
        book.chapters.extend(chapters)
        emit(on_progress, STAGE_FETCH, detail=f"fetched {page_url}")
    if not book.chapters:
        raise FetchError(f"no readable content found at {root}")
    return book, assets


def _fetch_html(client: PoliteClient, url: str) -> str:
    try:
        response = client.get(url)
    except FetchError:
        return ""
    content_type = response.headers.get("content-type", "")
    if "text/html" not in content_type:
        return ""
    return response.text


def _looks_single(page_html: str, root_url: str, declared: list[str]) -> bool:
    """A standalone article, not a site: no framework nav, and either a file
    URL or a lone heading with no internal links to walk."""
    if len(declared) >= 2:
        return False
    path = urlparse(root_url).path
    if Path(path).suffix.lower() in {".html", ".htm", ".xhtml"}:
        return True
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
    if soup.title and soup.title.string:
        return soup.title.string
    heading = soup.find(["h1", "h2"])
    if heading:
        return heading.get_text(" ", strip=True)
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
        on_progress=on_progress,
    )
    try:
        with tempfile.TemporaryDirectory(prefix="ebook2pdf-fetch-pdf-") as temp:
            epub_path = write_epub(book, assets, Path(temp) / "web-source.epub")
            emit(on_progress, STAGE_FETCH, detail="rendering PDF")
            return convert(epub_path, output, options, progress=on_progress)
    finally:
        shutil.rmtree(assets, ignore_errors=True)


__all__ = [
    "PoliteClient",
    "discover_pages",
    "fetch_book",
    "fetch_to_pdf",
    "write_epub",
    "write_single_html",
]
