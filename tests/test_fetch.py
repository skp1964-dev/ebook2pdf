"""Tests for web fetching and its polite HTTP client."""

from __future__ import annotations

import http.server
import shutil
import threading
from pathlib import Path
from types import SimpleNamespace
from urllib import robotparser
from zipfile import ZipFile

import pytest
from bs4 import BeautifulSoup

from ebook2pdf.errors import FetchError, RobotsDisallowedError
from ebook2pdf.exporters import OutputFormat
from ebook2pdf.exporters.epub import write_epub
from ebook2pdf.fetch import (
    _check_response_scope,
    _fetch_html,
    _LLMLinkRanker,
    _looks_single,
    _ordered_index_links,
    discover_pages,
    fetch_book,
    fetch_target_path,
    fetch_to_output,
)
from ebook2pdf.ingest.epub import read_epub
from ebook2pdf.net import (
    BACKOFF_REASONS,
    BACKOFF_SCHEDULE,
    DEFAULT_DELAY_SECONDS,
    PoliteClient,
)


def _make_http_server(
    routes: dict[str, str | tuple[int, str, str]],
) -> tuple[http.server.HTTPServer, str]:
    """Serve routes as HTML by default; tuple values are (status, type, body)."""

    class QuietHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            pass

        def do_GET(self) -> None:
            route = routes.get(self.path)
            if route is None:
                self.send_error(404)
                return
            if isinstance(route, tuple):
                status, content_type, body = route
            else:
                status, content_type, body = 200, "text/html; charset=utf-8", route
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.end_headers()
            self.wfile.write(body.encode("utf-8"))

    server = http.server.HTTPServer(("127.0.0.1", 0), QuietHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    return server, base


def _stop_server(server: http.server.HTTPServer) -> None:
    server.shutdown()
    server.server_close()


def test_looks_single_for_standalone_article() -> None:
    page = "<html><body><h1>Alone</h1><p>Just a paragraph.</p></body></html>"
    assert _looks_single(page, "http://example.test/article", [])


def test_looks_single_rejects_declared_navigation() -> None:
    page = '<nav><a href="/a">A</a><a href="/b">B</a></nav><h1>Title</h1>'
    assert not _looks_single(page, "http://example.test/page", ["/a", "/b"])


def test_looks_single_rejects_internal_links() -> None:
    page = '<h1>Title</h1><p><a href="/other">Next</a></p>'
    assert not _looks_single(page, "http://example.test/page", ["/other"])


def test_looks_single_accepts_html_file_url() -> None:
    page = "<html><body><h1>Title</h1><p>Content</p></body></html>"
    assert _looks_single(page, "http://example.test/page.html", [])


def test_fetch_book_translates_http_failure() -> None:
    server, base = _make_http_server({})
    try:
        with pytest.raises(FetchError, match="HTTP 404"):
            fetch_book(f"{base}/missing", delay=0, follow_robots=False)
    finally:
        _stop_server(server)


def test_robots_disallow_blocks_fetch() -> None:
    robots = "User-agent: *\nDisallow: /private\n"
    server, base = _make_http_server({"/robots.txt": robots, "/private": "secret"})
    try:
        with PoliteClient(delay=0) as client:
            with pytest.raises(RobotsDisallowedError, match="robots.txt forbids"):
                client.get(f"{base}/private")
    finally:
        _stop_server(server)


def test_backoff_constants() -> None:
    assert BACKOFF_SCHEDULE == (1.0, 4.0, 12.0)
    assert BACKOFF_REASONS == frozenset({429, 403, 503})
    assert DEFAULT_DELAY_SECONDS == 0.5


def test_polite_client_retries_rate_limited_responses(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeHttp:
        def __init__(self) -> None:
            self.statuses = iter((429, 503, 200))
            self.calls = 0

        def get(self, url: str) -> SimpleNamespace:
            self.calls += 1
            return SimpleNamespace(status_code=next(self.statuses))

        def close(self) -> None:
            pass

    client = PoliteClient(delay=0, follow_robots=False)
    fake = FakeHttp()
    client._client = fake  # type: ignore[assignment]
    waits: list[float] = []
    monkeypatch.setattr("ebook2pdf.net.time.sleep", waits.append)
    try:
        response = client._get_with_backoff("http://example.test/book")
        assert response.status_code == 200
        assert fake.calls == 3
        assert waits == [1.0, 4.0]
    finally:
        client.close()


def test_polite_client_stops_after_backoff_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeHttp:
        calls = 0

        def get(self, url: str) -> SimpleNamespace:
            self.calls += 1
            return SimpleNamespace(status_code=503)

        def close(self) -> None:
            pass

    client = PoliteClient(delay=0, follow_robots=False)
    fake = FakeHttp()
    client._client = fake  # type: ignore[assignment]
    waits: list[float] = []
    monkeypatch.setattr("ebook2pdf.net.time.sleep", waits.append)
    try:
        with pytest.raises(FetchError, match="HTTP 503"):
            client._get_with_backoff("http://example.test/book")
        assert fake.calls == 4
        assert waits == [1.0, 4.0, 12.0]
    finally:
        client.close()


def test_discover_pages_returns_breadth_first_order() -> None:
    routes = {
        "/": '<h1>Root</h1><a href="/ch1">One</a><a href="/ch2">Two</a>',
        "/ch1": '<h1>Chapter 1</h1><a href="/leaf">Leaf</a>',
        "/ch2": "<h1>Chapter 2</h1>",
        "/leaf": "<h1>Leaf</h1>",
    }
    server, base = _make_http_server(routes)
    try:
        with PoliteClient(delay=0, follow_robots=False) as client:
            pages = discover_pages(client, f"{base}/", max_pages=10, depth=2)
        assert pages == [f"{base}/", f"{base}/ch1", f"{base}/ch2", f"{base}/leaf"]
    finally:
        _stop_server(server)


def test_discover_pages_respects_max_pages_and_depth() -> None:
    routes = {
        "/": '<a href="/one">One</a><a href="/two">Two</a>',
        "/one": '<a href="/leaf">Leaf</a>',
        "/two": "<h1>Two</h1>",
        "/leaf": "<h1>Leaf</h1>",
    }
    server, base = _make_http_server(routes)
    try:
        with PoliteClient(delay=0, follow_robots=False) as client:
            limited = discover_pages(client, f"{base}/", max_pages=2, depth=4)
            shallow = discover_pages(client, f"{base}/", max_pages=10, depth=0)
        assert limited == [f"{base}/", f"{base}/one"]
        assert shallow == [f"{base}/"]
    finally:
        _stop_server(server)


def test_discover_pages_uses_optional_ranked_order() -> None:
    routes = {
        "/": '<h1>Root</h1><a href="/one">One</a><a href="/two">Two</a>',
        "/one": "<h1>One</h1>",
        "/two": "<h1>Two</h1>",
    }
    server, base = _make_http_server(routes)
    ranked: list[str] = []

    def rank(_page_url: str, links: list[str]) -> list[str]:
        ranked.extend(links)
        return list(reversed(links))

    try:
        with PoliteClient(delay=0, follow_robots=False) as client:
            pages = discover_pages(client, f"{base}/", depth=1, rank_links=rank)
        assert ranked == [f"{base}/one", f"{base}/two"]
        assert pages == [f"{base}/", f"{base}/two", f"{base}/one"]
    finally:
        _stop_server(server)


def test_aggressive_mode_requires_robots_and_enforces_caps() -> None:
    with pytest.raises(FetchError, match="always honors robots.txt"):
        fetch_book("https://example.test/", aggressive=True, follow_robots=False)
    with pytest.raises(FetchError, match="capped at 200 pages"):
        fetch_book("https://example.test/", aggressive=True, max_pages=201)
    with pytest.raises(FetchError, match="capped at depth 8"):
        fetch_book("https://example.test/", aggressive=True, depth=9)


def test_llm_link_ranker_only_submits_safe_bounded_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeLLM:
        calls = 0
        prompt = ""

        def status(self) -> SimpleNamespace:
            return SimpleNamespace(reachable=True)

        def chat(self, _system: str, user: str, *, timeout: float | None = None) -> str:
            self.calls += 1
            self.prompt = user
            return "[2, 0, 999, 2]"

    fake = FakeLLM()
    monkeypatch.setattr("ebook2pdf.fetch.LLMClient", lambda: fake)
    ranker = _LLMLinkRanker()
    links = [
        "https://example.test/first",
        "https://example.test/secret?token=do-not-send",
        "https://example.test/third",
    ]
    ranked = ranker("https://example.test/", links)
    assert ranked == [links[2], links[0], links[1]]
    assert "do-not-send" not in fake.prompt
    assert fake.calls == 1

    for _ in range(10):
        ranker("https://example.test/", ["https://example.test/a", "https://example.test/b"])
    assert fake.calls <= ranker._MAX_CALLS


def test_fetch_target_path_uses_safe_url_basename(tmp_path: Path) -> None:
    path = fetch_target_path("https://example.test/docs/a guide.html?secret=yes", "epub", tmp_path)
    assert path == tmp_path / "a-guide.epub"


def test_fetch_to_output_exports_epub(tmp_path: Path) -> None:
    server, base = _make_http_server(
        {
            "/single.html": "<html><title>Quick Guide</title><body><h1>Quick Guide</h1><p>Text.</p></body></html>"
        }
    )
    output = tmp_path / "guide.epub"
    try:
        result = fetch_to_output(
            f"{base}/single.html",
            output,
            OutputFormat.EPUB,
            delay=0,
            follow_robots=False,
        )
        assert result.output == output
        assert result.chapters == 1
        assert result.pages is None
        assert output.is_file() and output.stat().st_size > 0
    finally:
        _stop_server(server)


def test_web_page_keeps_page_title_and_sections_through_epub_roundtrip(
    tmp_path: Path,
) -> None:
    page = """<!doctype html><html><head><title>Quick Guide - Example Docs</title></head>
    <body><main>
      <header class="page-title"><h1>Quick Guide</h1></header>
      <p>Introductory prose for the page.</p>
      <article><h2 id="first">First section</h2><p>First section text.</p>
      <h2 id="second">Second section</h2><p>Second section text.</p></article>
    </main></body></html>"""
    server, base = _make_http_server({"/guide.html": page})
    assets: Path | None = None
    try:
        book, assets = fetch_book(
            f"{base}/guide.html",
            delay=0,
            follow_robots=False,
        )

        assert book.title == "Quick Guide"
        assert len(book.chapters) == 1
        chapter = book.chapters[0]
        assert chapter.title == "Quick Guide"
        content = BeautifulSoup(chapter.html, "lxml")
        assert content.find("h1") is None
        assert [heading.get_text(" ", strip=True) for heading in content.find_all("h2")] == [
            "First section",
            "Second section",
        ]

        epub_path = write_epub(book, assets, tmp_path / "guide.epub")
        with ZipFile(epub_path) as archive:
            assert "EPUB/nav.xhtml" in archive.namelist()

        roundtrip = read_epub(epub_path, tmp_path / "epub-work")
        assert len(roundtrip.chapters) == 1
        assert roundtrip.chapters[0].title == "Quick Guide"
        roundtrip_content = BeautifulSoup(roundtrip.chapters[0].html, "lxml")
        assert [
            heading.get_text(" ", strip=True) for heading in roundtrip_content.find_all("h2")
        ] == ["First section", "Second section"]
    finally:
        if assets is not None:
            shutil.rmtree(assets, ignore_errors=True)
        _stop_server(server)


def test_declared_mdbook_navigation_order_is_preserved() -> None:
    page = """<nav class="md-book__links">
      <a href="/chapter-z">Z</a><a href="/chapter-a">A</a>
    </nav>"""
    assert _ordered_index_links(page, "https://docs.example.test/guide/") == [
        "https://docs.example.test/chapter-z",
        "https://docs.example.test/chapter-a",
    ]


def test_fetch_html_accepts_html_content_type() -> None:
    server, base = _make_http_server({"/": "<h1>Hello</h1><p>World</p>"})
    try:
        with PoliteClient(delay=0, follow_robots=False) as client:
            text = _fetch_html(client, f"{base}/")
        assert "Hello" in text
    finally:
        _stop_server(server)


def test_fetch_html_rejects_non_html_content_type() -> None:
    server, base = _make_http_server({"/": (200, "text/plain", "plain text content")})
    try:
        with PoliteClient(delay=0, follow_robots=False) as client:
            text = _fetch_html(client, f"{base}/")
        assert text == ""
    finally:
        _stop_server(server)


def test_response_scope_rejects_redirect_outside_host_or_path() -> None:
    root = "https://docs.example.test/guide/"
    with pytest.raises(FetchError, match="redirect left the crawl"):
        _check_response_scope(
            SimpleNamespace(url="https://other.example.test/guide/"),
            root,
            root,
            "/guide/",
        )
    with pytest.raises(FetchError, match="redirect left the crawl"):
        _check_response_scope(
            SimpleNamespace(url="https://docs.example.test/outside/"),
            root,
            root,
            "/guide/",
        )


def test_site_crawl_delay_is_applied(monkeypatch: pytest.MonkeyPatch) -> None:
    rules = robotparser.RobotFileParser()
    rules.parse(["User-agent: *", "Crawl-delay: 2", "Disallow:"])
    client = PoliteClient(delay=0.25, follow_robots=False)
    client.robots["http://example.test"] = rules
    client._last_request["example.test"] = 10.0
    monkeypatch.setattr("ebook2pdf.net.time.monotonic", lambda: 11.0)
    waits: list[float] = []
    monkeypatch.setattr("ebook2pdf.net.time.sleep", waits.append)
    try:
        client._wait("http://example.test/book")
        assert waits == [1.0]
        no_delay_rules = robotparser.RobotFileParser()
        no_delay_rules.parse(["User-agent: *", "Disallow:"])
        client.robots["http://example.test"] = no_delay_rules
        assert client._site_delay("http://example.test/book") == 0.25
    finally:
        client.close()


def test_fetch_book_stages_referenced_images(web_site: dict) -> None:
    book, assets = fetch_book(f"{web_site['base']}/", delay=0, follow_robots=False)
    try:
        assert len(book.chapters) >= 3
        image_paths = [
            assets / Path(image.get("src", "")).name
            for chapter in book.chapters
            for image in BeautifulSoup(chapter.html, "lxml").find_all("img")
        ]
        assert image_paths
        assert all(path.is_file() for path in image_paths)
    finally:
        shutil.rmtree(assets, ignore_errors=True)
