"""Editable Rich Text Format serialization for the normalized book model."""

from __future__ import annotations

import io
import re
from pathlib import Path
from urllib.parse import quote

from bs4 import NavigableString, Tag
from PIL import Image

from ..config import DEFAULT_BODY_ALIGNMENT
from ..model import Book
from .common import chapter_heading, find_asset, html_body

_BODY_ALIGNMENT = r"\qj" if DEFAULT_BODY_ALIGNMENT == "justify" else r"\ql"


def _escape_rtf(value: str) -> str:
    """Escape RTF delimiters and encode non-ASCII text as Unicode controls."""
    chunks: list[str] = []
    for char in value:
        codepoint = ord(char)
        if char in "\\{}":
            chunks.append("\\" + char)
        elif char == "\n":
            chunks.append(r"\line ")
        elif char == "\r":
            continue
        elif codepoint < 0x80:
            chunks.append(char)
        else:
            encoded = char.encode("utf-16-le")
            for offset in range(0, len(encoded), 2):
                unit = encoded[offset] | (encoded[offset + 1] << 8)
                signed = unit if unit < 0x8000 else unit - 0x10000
                chunks.append(f"\\u{signed}?")
    return "".join(chunks)


def _inline(node, book: Book, assets_dir: Path | None) -> str:
    if isinstance(node, NavigableString):
        text = re.sub(r"\s+", " ", str(node))
        return _escape_rtf(text)
    if not isinstance(node, Tag):
        return ""
    name = node.name.lower()
    if name == "br":
        return r"\line "
    if name == "img":
        return _image(node, book, assets_dir)
    content = "".join(_inline(child, book, assets_dir) for child in node.children)
    if name in {"b", "strong"}:
        return "{\\b " + content + "}"
    if name in {"i", "em", "cite", "dfn"}:
        return "{\\i " + content + "}"
    if name in {"u", "ins"}:
        return "{\\ul " + content + "}"
    if name in {"s", "del", "strike"}:
        return "{\\strike " + content + "}"
    if name == "code":
        return "{\\f1\\fs18 " + content + "}"
    if name == "a":
        href = str(node.get("href") or "").strip()
        if href.startswith(("http://", "https://", "mailto:")):
            destination = quote(href, safe=":/?#[]@!$&'()*+,;=%-._~")
            return (
                '{\\field{\\*\\fldinst HYPERLINK "'
                + destination
                + '"}{\\fldrslt\\ul\\cf2 '
                + content
                + "}}"
            )
        return content
    if name == "sup":
        return "{\\super " + content + "}"
    if name == "sub":
        return "{\\sub " + content + "}"
    return content


def _image(node: Tag, book: Book, assets_dir: Path | None) -> str:
    source = find_asset(book, str(node.get("src") or ""), assets_dir)
    if source is None:
        alt = str(node.get("alt") or "").strip()
        return "[Image: " + _escape_rtf(alt) + "]" if alt else ""
    try:
        with Image.open(source) as image:
            width, height = image.size
            data = io.BytesIO()
            image.convert("RGB").save(data, format="PNG")
    except (OSError, ValueError):
        alt = str(node.get("alt") or "").strip()
        return "[Image: " + _escape_rtf(alt) + "]" if alt else ""
    max_width = 9360  # six and a half inches in twips
    width_goal = min(max_width, width * 15)
    height_goal = int(height * width_goal / width) if width else 0
    hex_data = data.getvalue().hex()
    return (
        "\\par{\\pict\\pngblip"
        f"\\picw{width}\\pich{height}\\picwgoal{width_goal}\\pichgoal{height_goal}\n"
        f"{hex_data}"
        "}\\par\n"
    )


def _list(node: Tag, book: Book, assets_dir: Path | None, ordered: bool) -> str:
    result: list[str] = []
    item_number = 0
    for item in node.find_all("li", recursive=False):
        item_number += 1
        prefix = f"{item_number}." if ordered else "\u2022"
        inline: list[str] = []
        nested: list[str] = []
        for child in item.children:
            if isinstance(child, Tag) and child.name in {"ul", "ol"}:
                nested.append(_list(child, book, assets_dir, child.name == "ol"))
            elif isinstance(child, Tag) and child.name in {"p", "div"}:
                inline.append("".join(_inline(part, book, assets_dir) for part in child.children))
            else:
                inline.append(_inline(child, book, assets_dir))
        result.append(
            r"\pard"
            + _BODY_ALIGNMENT
            + r"\fi-360\li720 "
            + _escape_rtf(prefix)
            + r"\tab "
            + "".join(inline)
            + r"\par"
            + "\n"
        )
        result.extend(nested)
    return "".join(result)


def _table(node: Tag, book: Book, assets_dir: Path | None) -> str:
    rows = node.find_all("tr")
    if not rows:
        return ""
    cells_by_row = [row.find_all(["th", "td"], recursive=False) for row in rows]
    columns = max((len(row) for row in cells_by_row), default=0)
    if not columns:
        return ""
    cell_width = 9360 // columns
    result: list[str] = []
    for cells in cells_by_row:
        result.append(r"\trowd\trgaph108\trleft0")
        result.extend(f"\\cellx{cell_width * index}" for index in range(1, columns + 1))
        result.append("\n")
        for index in range(columns):
            content = ""
            if index < len(cells):
                cell = cells[index]
                content = "".join(_inline(child, book, assets_dir) for child in cell.children)
                if cell.name == "th":
                    content = "{\\b " + content + "}"
        result.append(r"\intbl" + _BODY_ALIGNMENT + " " + content + r"\cell ")
        result.append(r"\row" + "\n")
    return "".join(result)


def _blocks(node, book: Book, assets_dir: Path | None) -> str:
    if isinstance(node, NavigableString):
        text = re.sub(r"\s+", " ", str(node)).strip()
        if not text:
            return ""
        return r"\pard" + _BODY_ALIGNMENT + " " + _escape_rtf(text) + r"\par"
    if not isinstance(node, Tag):
        return ""
    name = node.name.lower()
    if name in {"ul", "ol"}:
        return _list(node, book, assets_dir, name == "ol")
    if name == "table":
        return _table(node, book, assets_dir)
    if name == "pre":
        text = node.get_text().replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")
        lines = text.split("\n")
        code = r"\line ".join(_escape_rtf(line) for line in lines)
        return "{\\pard\\f1\\fs18\\li360 " + code + r"\par}" + "\n"
    if name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
        size = max(24, 34 - int(name[1]) * 2)
        content = "".join(_inline(child, book, assets_dir) for child in node.children)
        return f"{{\\pard\\keepn\\b\\fs{size} {content}\\par}}\n"
    if name in {"p", "div", "section", "article", "figure", "figcaption", "blockquote"}:
        prefix = (
            r"\pard" + _BODY_ALIGNMENT + r"\li720 "
            if name == "blockquote"
            else r"\pard" + _BODY_ALIGNMENT + " "
        )
        if name == "figure":
            content = "".join(_blocks(child, book, assets_dir) for child in node.children)
            return content
        content = "".join(_inline(child, book, assets_dir) for child in node.children)
        if name == "figcaption":
            content = "{\\i " + content + "}"
        return prefix + content + r"\par" + "\n"
    if name == "hr":
        return r"\pard\brdrb\brdrs\brdrw10\par" + "\n"
    if name == "img":
        return _image(node, book, assets_dir)
    return "".join(_blocks(child, book, assets_dir) for child in node.children)


def _document_info(book: Book) -> str:
    title = _escape_rtf(book.title)
    author = _escape_rtf(book.author)
    return "{\\info{\\title " + title + "}{\\author " + author + "}}\n"


def write_rtf(book: Book, output: Path, *, assets_dir: Path | None = None) -> Path:
    """Write editable RTF with headings, inline styles, tables and embedded images."""
    output.parent.mkdir(parents=True, exist_ok=True)
    parts = [
        r"{\rtf1\ansi\deff0\viewkind4\uc1",
        r"{\fonttbl{\f0\froman\fcharset0 Times New Roman;}{\f1\fmodern\fcharset0 Consolas;}}",
        r"{\colortbl;\red0\green0\blue0;\red0\green85\blue150;}",
        _document_info(book),
        "\\pard\\qc\\b\\fs36 " + _escape_rtf(book.title) + r"\par",
    ]
    if book.author:
        parts.append("\\pard\\qc\\fs22 " + _escape_rtf(book.author) + r"\par")
    parts.append(r"\pard\plain\f0\fs24" + _BODY_ALIGNMENT)
    for chapter in book.chapters:
        heading = chapter_heading(chapter)
        if heading:
            parts.append("{\\pard\\keepn\\b\\fs30 " + _escape_rtf(heading) + r"\par}" + "\n")
        body = html_body(chapter.html)
        for child in body.children:
            parts.append(_blocks(child, book, assets_dir))
        parts.append(r"\pard\par")
    parts.append("}")
    output.write_text("\n".join(parts), encoding="ascii", errors="strict", newline="")
    return output


__all__ = ["write_rtf"]
