"""EPUB writer shared by conversion and web-fetch workflows."""

from __future__ import annotations

import hashlib
import mimetypes
from pathlib import Path

from bs4 import BeautifulSoup

from ..model import Book
from .common import find_asset


def _media_type(path: Path) -> str:
    return mimetypes.guess_type(path.name)[0] or "application/octet-stream"


def write_epub(book: Book, assets: Path, out_path: Path) -> Path:
    """Write an EPUB containing the book chapters and locally staged images."""
    from ebooklib import epub

    volume = epub.EpubBook()
    digest = hashlib.sha256(book.title.encode("utf-8")).hexdigest()[:16]
    volume.set_identifier(f"ebook2pdf-{digest}")
    volume.set_title(book.title)
    volume.set_language(book.language or "en")
    if book.author:
        volume.add_author(book.author)

    image_items: dict[Path, str] = {}
    chapters = []
    for index, chapter in enumerate(book.chapters, start=1):
        soup = BeautifulSoup(chapter.html, "lxml")
        for image in list(soup.find_all("img")):
            source = find_asset(book, str(image.get("src") or ""), assets)
            if source is None:
                image.decompose()
                continue
            if source not in image_items:
                image_name = f"image-{len(image_items) + 1:04d}{source.suffix.lower()}"
                image_items[source] = image_name
            image["src"] = "../images/" + image_items[source]
        body = soup.body.decode_contents() if soup.body else soup.decode_contents()
        item = epub.EpubHtml(title=chapter.title, file_name=f"text/chapter-{index:04d}.xhtml")
        item.content = f"<html><body>{body}</body></html>".encode()
        volume.add_item(item)
        chapters.append(item)

    for index, (source, name) in enumerate(image_items.items(), start=1):
        image_item = epub.EpubItem(
            uid=f"image-{index}",
            file_name=f"images/{name}",
            media_type=_media_type(source),
        )
        image_item.set_content(source.read_bytes())
        volume.add_item(image_item)

    volume.toc = tuple(chapters)
    volume.add_item(epub.EpubNcx())
    volume.add_item(epub.EpubNav())
    volume.spine = ["nav", *chapters]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    epub.write_epub(str(out_path), volume)
    return out_path


__all__ = ["write_epub"]
