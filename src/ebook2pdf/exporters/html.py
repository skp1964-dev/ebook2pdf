"""Single-file HTML writer shared by conversion and web-fetch workflows."""

from __future__ import annotations

import base64
import html
import mimetypes
from pathlib import Path

from bs4 import BeautifulSoup

from ..model import Book
from .common import BODY_ALIGNMENT_CSS, find_asset


def write_single_html(book: Book, assets: Path, out_path: Path) -> Path:
    """Write one HTML document with staged images embedded as data URLs."""
    sections: list[str] = []
    for chapter in book.chapters:
        soup = BeautifulSoup(chapter.html, "lxml")
        for image in list(soup.find_all("img")):
            source = find_asset(book, str(image.get("src") or ""), assets)
            if source is None:
                image.decompose()
                continue
            media_type = mimetypes.guess_type(source.name)[0] or "application/octet-stream"
            encoded = base64.b64encode(source.read_bytes()).decode("ascii")
            image["src"] = f"data:{media_type};base64,{encoded}"
        content = soup.body.decode_contents() if soup.body else soup.decode_contents()
        sections.append(f"<section>{content}</section>")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        '<!doctype html>\n<html>\n<head><meta charset="utf-8">'
        f"<title>{html.escape(book.title)}</title><style>{BODY_ALIGNMENT_CSS}</style></head>\n"
        f"<body>{''.join(sections)}</body>\n</html>\n",
        encoding="utf-8",
        newline="",
    )
    return out_path


__all__ = ["write_single_html"]
