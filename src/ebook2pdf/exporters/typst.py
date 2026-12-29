"""Typst source generation from normalized chapter HTML."""

from __future__ import annotations

import re
from pathlib import Path

from bs4 import NavigableString, Tag

from ..config import DEFAULT_BODY_ALIGNMENT
from ..model import Book
from .common import AssetCollector, chapter_heading, html_body, tag_classes


def _markup_escape(text: str) -> str:
    """Escape Typst markup metacharacters in ordinary prose."""
    escaped = text.replace("\\", r"\\")
    for char in ("#", "$", "*", "_", "[", "]", "<", ">", "@", "`"):
        escaped = escaped.replace(char, "\\" + char)
    return re.sub(r"(^|\n)([-+])(?= )", r"\1\\\2", escaped)


def _string_literal(text: str) -> str:
    """Encode a Python string as a Typst string literal."""
    chunks: list[str] = []
    for char in text:
        if char == "\\":
            chunks.append(r"\\")
        elif char == '"':
            chunks.append(r"\"")
        elif char == "\n":
            chunks.append(r"\n")
        elif char == "\r":
            chunks.append(r"\r")
        elif char == "\t":
            chunks.append(r"\t")
        elif ord(char) < 0x20:
            chunks.append(f"\\u{{{ord(char):x}}}")
        else:
            chunks.append(char)
    return '"' + "".join(chunks) + '"'


def _raw(text: str, *, lang: str = "", block: bool = False) -> str:
    args = [_string_literal(text)]
    if lang:
        args.append(f"lang: {_string_literal(lang)}")
    if block:
        args.append("block: true")
    return "#raw(" + ", ".join(args) + ")"


def _inline(node, assets: AssetCollector) -> str:
    if isinstance(node, NavigableString):
        return _markup_escape(re.sub(r"\s+", " ", str(node)))
    if not isinstance(node, Tag):
        return ""
    name = node.name.lower()
    if name == "br":
        return "\\ "
    if name == "img":
        return _image(node, assets)
    content = "".join(_inline(child, assets) for child in node.children)
    if name in {"b", "strong"}:
        return f"*{content}*"
    if name in {"i", "em", "cite", "dfn"}:
        return f"_{content}_"
    if name == "code":
        return _raw(node.get_text())
    if name == "a":
        href = str(node.get("href") or "").strip()
        if href.startswith(("http://", "https://", "mailto:")):
            return f"#link({_string_literal(href)})[{content}]"
        return content
    if name == "sup":
        return f"#super[{content}]"
    if name == "sub":
        return f"#sub[{content}]"
    if name in {"s", "del", "strike"}:
        return content
    return content


def _image(node: Tag, assets: AssetCollector) -> str:
    src = str(node.get("src") or "")
    path = assets.image(src)
    if path is None:
        alt = str(node.get("alt") or "").strip()
        return _markup_escape(f"[Image: {alt}]" if alt else "")
    return f"#image({_string_literal(path)})"


def _list(node: Tag, assets: AssetCollector, depth: int = 0) -> str:
    marker = "+" if node.name.lower() == "ol" else "-"
    result: list[str] = []
    indent = "  " * depth
    for item in node.find_all("li", recursive=False):
        inline: list[str] = []
        nested: list[str] = []
        for child in item.children:
            if isinstance(child, Tag) and child.name.lower() in {"ul", "ol"}:
                nested.append(_list(child, assets, depth + 1))
            elif isinstance(child, Tag) and child.name.lower() in {"p", "div"}:
                inline.append("".join(_inline(part, assets) for part in child.children))
            else:
                inline.append(_inline(child, assets))
        result.append(f"{indent}{marker} {''.join(inline).strip()}")
        result.extend(part for block in nested for part in block.splitlines())
    return "\n".join(result)


def _table(node: Tag, assets: AssetCollector) -> str:
    rows = node.find_all("tr")
    cells_by_row = [row.find_all(["th", "td"], recursive=False) for row in rows]
    columns = max((len(row) for row in cells_by_row), default=0)
    if not columns:
        return ""
    values: list[str] = []
    for row_index, cells in enumerate(cells_by_row):
        for column in range(columns):
            if column < len(cells):
                cell = cells[column]
                content = "".join(_inline(child, assets) for child in cell.children).strip()
                if row_index == 0 and cell.name == "th":
                    content = f"*{content}*"
            else:
                content = ""
            values.append(f"[{content}]")
    return f"#table(columns: {columns},\n  " + ",\n  ".join(values) + "\n)"


def _blocks(node, assets: AssetCollector) -> str:
    if isinstance(node, NavigableString):
        text = re.sub(r"\s+", " ", str(node)).strip()
        return _markup_escape(text) if text else ""
    if not isinstance(node, Tag):
        return ""
    name = node.name.lower()
    if name in {"ul", "ol"}:
        return _list(node, assets)
    if name == "table":
        return _table(node, assets)
    if name == "pre":
        code = node.find("code")
        classes = (tag_classes(code) if code else []) + tag_classes(node)
        lang = next(
            (str(c).removeprefix("language-") for c in classes if str(c).startswith("language-")),
            "",
        )
        return _raw(node.get_text().rstrip("\n"), lang=lang, block=True)
    if name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
        # Chapter titles are level one; content headings remain nested beneath them.
        level = max(2, int(name[1]))
        heading = "".join(_inline(child, assets) for child in node.children).strip()
        return "=" * level + " " + heading
    if name == "img":
        return _image(node, assets)
    if name == "blockquote":
        content = "\n".join(
            value for child in node.children if (value := _blocks(child, assets)).strip()
        )
        return content
    if name in {"p", "div", "section", "article", "figure", "figcaption"}:
        content = "".join(_inline(child, assets) for child in node.children).strip()
        if name == "figcaption" and content:
            return f"_Figure: {content}_"
        return content
    return "\n".join(value for child in node.children if (value := _blocks(child, assets)).strip())


def write_typst(book: Book, output: Path, *, assets_dir: Path | None = None) -> Path:
    """Write editable Typst markup, copying referenced media to a sidecar directory."""
    output.parent.mkdir(parents=True, exist_ok=True)
    assets = AssetCollector(book, output, assets_dir)
    justified = str(DEFAULT_BODY_ALIGNMENT == "justify").lower()
    parts: list[str] = [f"#set par(justify: {justified})"]
    cover = assets.cover()
    if cover:
        parts.append(f"#image({_string_literal(cover)})")
    if book.title:
        parts.append("= " + _markup_escape(book.title))
    if book.author:
        parts.append("_" + _markup_escape(book.author) + "_")
    for chapter in book.chapters:
        heading = chapter_heading(chapter)
        if heading:
            parts.append("\n= " + _markup_escape(heading))
        body = html_body(chapter.html)
        for child in body.children:
            rendered = _blocks(child, assets).strip()
            if rendered:
                parts.append(rendered)
    output.write_text("\n\n".join(parts).rstrip() + "\n", encoding="utf-8", newline="")
    return output


__all__ = ["write_typst"]
