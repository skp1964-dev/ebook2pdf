"""Coverage for the shared helpers in ebook2pdf.exporters.common."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from bs4 import BeautifulSoup

from ebook2pdf.config import Style
from ebook2pdf.exporters.common import (
    AssetCollector,
    chapter_heading,
    direct_tags,
    find_asset,
    html_body,
    inline_text,
    safe_stem,
    tag_classes,
    title_is_left,
    walk_blocks,
)
from ebook2pdf.model import Book, Chapter


def test_direct_tags_skips_text_nodes() -> None:
    soup = BeautifulSoup("<p>a</p> stray text <div>b</div>", "lxml")
    assert [tag.name for tag in direct_tags(soup.body)] == ["p", "div"]


def test_walk_blocks_on_text_collects_truthy_values() -> None:
    soup = BeautifulSoup("<p>kept</p> tail text", "lxml")
    seen: list[str] = []

    def on_text(node):
        text = str(node).strip()
        seen.append(text)
        return text

    collected = walk_blocks(
        soup.body,
        {"p": lambda tag: tag.get_text()},
        on_text=on_text,
    )
    assert collected == ["kept", "tail text"]
    assert seen == ["tail text"]


def test_walk_blocks_ignores_doctype_children() -> None:
    soup = BeautifulSoup("<!DOCTYPE html><html><p>text</p></html>", "lxml")
    assert walk_blocks(soup, {"p": lambda tag: tag.get_text()}) == ["text"]


def test_walk_blocks_join_unhandled_nests() -> None:
    soup = BeautifulSoup("<div><p>one</p><p>two</p></div>", "lxml")
    handlers = {"p": lambda tag: tag.get_text()}
    assert walk_blocks(soup.body, handlers, join_unhandled=True) == ["one\ntwo"]


def test_walk_blocks_without_join_collects_individually() -> None:
    soup = BeautifulSoup("<div><p>one</p><p>two</p></div>", "lxml")
    assert walk_blocks(soup.body, {"p": lambda tag: tag.get_text()}) == ["one", "two"]


def test_find_asset_resolves_in_assets_dir(tmp_path: Path) -> None:
    image = tmp_path / "img.png"
    image.write_bytes(b"\x89PNG")
    book = Book(title="t", workdir=tmp_path)
    assert find_asset(book, "img.png", assets_dir=tmp_path) == image


def test_find_asset_rejects_url_scheme() -> None:
    assert find_asset(Book(title="t"), "http://example.com/img.png") is None


def test_find_asset_rejects_empty_path() -> None:
    assert find_asset(Book(title="t"), "") is None


def test_find_asset_rejects_path_escape(tmp_path: Path) -> None:
    image = tmp_path / "img.png"
    image.write_bytes(b"\x89PNG")
    book = Book(title="t", workdir=tmp_path)
    assert find_asset(book, "../../etc/passwd", assets_dir=tmp_path) is None


def test_find_asset_missing_file_returns_none(tmp_path: Path) -> None:
    book = Book(title="t", workdir=tmp_path)
    assert find_asset(book, "missing.png", assets_dir=tmp_path) is None


def test_asset_collector_copy_cache(tmp_path: Path) -> None:
    image = tmp_path / "img.png"
    image.write_bytes(b"\x89PNG")
    book = Book(title="t", workdir=tmp_path)
    output = tmp_path / "out.pdf"
    collector = AssetCollector(book, output, assets_dir=tmp_path)
    first = collector._copy(image, "images")
    second = collector._copy(image, "images")
    assert first == second
    assert (tmp_path / first).is_file()


def test_inline_text_normalizes_whitespace() -> None:
    soup = BeautifulSoup("<p>  hello   world  </p>", "lxml")
    assert inline_text(soup.p) == "hello world"


def test_tag_classes_branches() -> None:
    soup = BeautifulSoup('<p class="a b">x</p><p>y</p>', "lxml")
    paragraphs = soup.find_all("p")
    assert tag_classes(paragraphs[0]) == ["a", "b"]
    assert tag_classes(paragraphs[1]) == []
    fake = SimpleNamespace(get=lambda name, default=None: "a b" if name == "class" else default)
    assert tag_classes(fake) == ["a", "b"]


def test_title_is_left() -> None:
    assert title_is_left(Style.OREILLY) is True
    assert title_is_left(Style.RHEINWERK) is True
    assert title_is_left(Style.MANNING) is False
    assert title_is_left(None) is False


def test_chapter_heading_prefixes_label() -> None:
    assert (
        chapter_heading(Chapter(title="Getting Started", label="Chapter 1", html=""))
        == "Chapter 1: Getting Started"
    )


def test_chapter_heading_skips_duplicate_label() -> None:
    assert (
        chapter_heading(Chapter(title="Chapter 1: Getting Started", label="Chapter 1", html=""))
        == "Chapter 1: Getting Started"
    )


def test_chapter_heading_label_only() -> None:
    assert chapter_heading(Chapter(title="", label="Chapter 1", html="")) == "Chapter 1"


def test_html_body_returns_body_or_soup() -> None:
    assert html_body("<p>x</p>").name == "body"
    assert isinstance(html_body(""), BeautifulSoup)


def test_safe_stem_sanitizes_and_keeps_extension() -> None:
    assert safe_stem("weird name!.Txt") == "weird_name.txt"
    assert safe_stem("") == "asset"
