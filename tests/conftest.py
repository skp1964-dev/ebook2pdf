from __future__ import annotations

import http.server
import os
import threading
from pathlib import Path

import pytest

# Deterministic CLI rendering for tests: plain, wide, and independent
# of the CI environment.
# GitHub Actions exports GITHUB_ACTIONS, so typer forces rich's terminal
# mode; the option highlighter then splits "--agent-prompt" across
# hyphen-delimited ANSI runs and substring assertions on help output
# fail. Consoles outside typer pick color up from FORCE_COLOR instead.
# _TYPER_FORCE_DISABLE_TERMINAL (read when typer imports, so it must be
# set before the CLI import) disables typer's forced terminal;
# TTY_COMPATIBLE=0 makes every rich console report a non-terminal even
# when FORCE_COLOR is set; wide COLUMNS stops tokens wrapping in panels.
os.environ["COLUMNS"] = "200"
os.environ["_TYPER_FORCE_DISABLE_TERMINAL"] = "1"
os.environ["TTY_COMPATIBLE"] = "0"
from ebooklib import epub
from PIL import Image


def _cover_bytes(tmp_path: Path) -> bytes:
    image = Image.new("RGB", (120, 180), (32, 80, 120))
    path = tmp_path / "cover-seed.png"
    image.save(path)
    return path.read_bytes()


def _write_epub(path: Path, chapters: list[tuple[str, str]], title: str) -> Path:
    book = epub.EpubBook()
    book.set_identifier("ebook2pdf-test")
    book.set_title(title)
    book.set_language("en")
    book.add_author("Test Author")
    book.set_cover("cover.jpg", _cover_bytes(path.parent))
    items = []
    for index, (chapter_title, body) in enumerate(chapters, start=1):
        item = epub.EpubHtml(title=chapter_title, file_name=f"chap_{index}.xhtml", lang="en")
        item.content = f"""<html><body>{body}</body></html>"""
        book.add_item(item)
        items.append(item)
    book.toc = tuple(items)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", *items]
    epub.write_epub(str(path), book)
    return path


@pytest.fixture
def normal_epub(tmp_path: Path) -> Path:
    body1 = """
    <h1>Chapter 1: Getting Started</h1>
    <h2>Installation</h2>
    <p>Install the package with pip and then run the command.</p>
    <pre><code class="language-bash">pip install ebook2pdf
ebook2pdf convert book.epub</code></pre>
    <h2>Configuration</h2>
    <p>The configuration file contains a title and an author.</p>
    <table><thead><tr><th>Option</th><th>Value</th></tr></thead>
    <tbody><tr><td>style</td><td>manning</td></tr></tbody></table>
    <ul><li>First item</li><li>Second item</li></ul>
    <blockquote><p><strong>Note:</strong> Keep the margins safe.</p></blockquote>
    """
    body2 = """
    <h1>Chapter 2: Advanced Use</h1>
    <p>This chapter covers the round-trip check and the optional model pass.</p>
    <pre><code class="language-python">def main():
    return "roundtrip"
</code></pre>
    """
    return _write_epub(
        tmp_path / "normal.epub", [("Chapter 1", body1), ("Chapter 2", body2)], "Fixture Book"
    )


@pytest.fixture
def pdf_derived_epub(tmp_path: Path) -> Path:
    body = """
    <h1>Chapter 1</h1>
    <h2>Getting Started</h2>
    <p class="class_s5K-0">Overview</p>
    <p class="class_s4J-0">A full-stack web application is a complete software application that encompasses both frontend and backend components.</p>
    <p class="class_s9S">Example Python:</p>
    <p class="class_s9U">Python</p>
    <p class="class_s9U">from fastapi import FastAPI</p>
    <p class="class_s9X">app = FastAPI()</p>
    <p class="class_s9X">async def root():</p>
    <p class="class_sAB">return {"message": "Hello"}</p>
    <p class="class_s5K-0">Key Features</p>
    <p class="class_s4U-0">●<span> </span>FastAPI: High performance.</p>
    <p class="class_s4W-0">●<span> </span>React: Component based.</p>
    <p class="class_s4W-0">●<span> </span>MongoDB: Flexible documents.</p>
    <h5>Hidden Section</h5>
    <p class="class_s4J-0">This section is stored as h5 but is a real section.</p>
    <h1>Chapter 2</h1>
    <h2>Second Chapter</h2>
    <p class="class_s4J-0">The second chapter lives in the same spine document.</p>
    """
    return _write_epub(tmp_path / "pdf-derived.epub", [("PDF-derived", body)], "PDF Derived")


@pytest.fixture
def markdown_book(tmp_path: Path) -> Path:
    path = tmp_path / "notes.md"
    path.write_text(
        """# Chapter 1: Getting Started

This is a short technical book used to test **ebook2pdf**.

## Installation

```bash
pip install ebook2pdf
```

| Feature | Value |
| --- | --- |
| Style | Manning |

- First item
- Second item

> **Note:** A note block.
""",
        encoding="utf-8",
    )
    return path


@pytest.fixture
def web_site(tmp_path: Path) -> dict:
    """A minimal mdBook-style website served on localhost for fetch tests.

    Serves:
      - /         : index with nav links to ch1, ch2, article
      - /ch1      : Chapter 1
      - /ch2      : Chapter 2
      - /article  : a standalone article
      - /pic.png  : a small PNG image
    """
    # Build simple HTML pages
    index_html = """<!doctype html>
<html><head><meta charset="utf-8"><title>Test Book</title></head>
<body>
<h1>Contents</h1>
<nav>
  <a href="/ch1">Chapter 1</a> |
  <a href="/ch2">Chapter 2</a> |
  <a href="/article">Article</a>
</nav>
<h2>Welcome</h2>
<p>This is a test documentation site.</p>
</body></html>"""

    ch1_html = """<!doctype html>
<html><head><meta charset="utf-8"><title>Chapter 1</title></head>
<body>
<h1>Chapter 1: Introduction</h1>
<p>This is chapter 1 content.</p>
<p>Some text with <strong>formatting</strong>.</p>
<p><img src="/pic.png" alt="Test image"></p>
</body></html>"""

    ch2_html = """<!doctype html>
<html><head><meta charset="utf-8"><title>Chapter 2</title></head>
<body>
<h1>Chapter 2: Advanced</h1>
<p>This is chapter 2 content.</p>
<p>More advanced topics.</p>
</body></html>"""

    article_html = """<!doctype html>
<html><head><meta charset="utf-8"><title>Article</title></head>
<body>
<h1>Standalone Article</h1>
<p>This is a standalone article with a lone h1 and no internal links.</p>
<p>It should be detected as a single-page.</p>
</body></html>"""

    # Create a small PNG image
    from PIL import Image

    img = Image.new("RGB", (100, 100), (32, 80, 120))
    img_path = tmp_path / "pic.png"
    img.save(img_path)

    # Set up a simple HTTP server
    handler_class = http.server.BaseHTTPRequestHandler

    class QuietHandler(handler_class):
        def log_message(self, format, *args):
            pass  # suppress log output

    class IndexHandler(QuietHandler):
        def do_GET(self):
            if self.path == "/":
                self.send_response(200)
                self.send_header("Content-type", "text/html")
                self.end_headers()
                self.wfile.write(index_html.encode())
            elif self.path == "/ch1":
                self.send_response(200)
                self.send_header("Content-type", "text/html")
                self.end_headers()
                self.wfile.write(ch1_html.encode())
            elif self.path == "/ch2":
                self.send_response(200)
                self.send_header("Content-type", "text/html")
                self.end_headers()
                self.wfile.write(ch2_html.encode())
            elif self.path == "/article":
                self.send_response(200)
                self.send_header("Content-type", "text/html")
                self.end_headers()
                self.wfile.write(article_html.encode())
            elif self.path == "/pic.png":
                self.send_response(200)
                self.send_header("Content-type", "image/png")
                self.end_headers()
                self.wfile.write(img_path.read_bytes())
            else:
                self.send_response(404)
                self.end_headers()
            return

    def run_server():
        server = http.server.HTTPServer(("127.0.0.1", 0), IndexHandler)
        return server

    server = run_server()
    port = server.server_address[1]

    # Run server in a thread
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    yield {"server": server, "port": port, "base": f"http://127.0.0.1:{port}"}

    server.shutdown()
    server.server_close()
