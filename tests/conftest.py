from __future__ import annotations

from pathlib import Path

import pytest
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
