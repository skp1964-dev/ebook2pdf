"""Typst source generation from normalized chapter HTML."""

from __future__ import annotations

import re
from pathlib import Path

from bs4 import NavigableString, Tag

from ..config import DEFAULT_BODY_ALIGNMENT, STYLE_MARGINS_CM, Style
from ..model import Book
from .common import (
    AssetCollector,
    BlockHandler,
    chapter_heading,
    html_body,
    tag_classes,
    title_is_left,
    walk_blocks,
)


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


def _text(node: NavigableString) -> str:
    """Render a loose text node as escaped, whitespace-normalized markup."""
    text = re.sub(r"\s+", " ", str(node)).strip()
    return _markup_escape(text) if text else ""


def _block_handlers(assets: AssetCollector) -> dict[str, BlockHandler]:
    def heading(tag: Tag) -> str:
        # Chapter titles are level one; content headings remain nested beneath them.
        level = max(2, int(tag.name[1]))
        content = "".join(_inline(child, assets) for child in tag.children).strip()
        return "=" * level + " " + content

    def pre(tag: Tag) -> str:
        code = tag.find("code")
        classes = (tag_classes(code) if code else []) + tag_classes(tag)
        lang = next(
            (str(c).removeprefix("language-") for c in classes if str(c).startswith("language-")),
            "",
        )
        return _raw(tag.get_text().rstrip("\n"), lang=lang, block=True)

    def inline_block(tag: Tag) -> str:
        content = "".join(_inline(child, assets) for child in tag.children).strip()
        if tag.name.lower() == "figcaption" and content:
            return f"_Figure: {content}_"
        return content

    def blockquote(tag: Tag) -> str:
        content = "\n".join(
            value
            for value in walk_blocks(
                tag, _block_handlers(assets), on_text=_text, join_unhandled=True
            )
            if value.strip()
        )
        return content

    return {
        "ul": lambda tag: _list(tag, assets),
        "ol": lambda tag: _list(tag, assets),
        "table": lambda tag: _table(tag, assets),
        "pre": pre,
        "h1": heading,
        "h2": heading,
        "h3": heading,
        "h4": heading,
        "h5": heading,
        "h6": heading,
        "img": lambda tag: _image(tag, assets),
        "blockquote": blockquote,
        "p": inline_block,
        "div": inline_block,
        "section": inline_block,
        "article": inline_block,
        "figure": inline_block,
        "figcaption": inline_block,
    }


def write_typst(
    book: Book,
    output: Path,
    *,
    assets_dir: Path | None = None,
    style: Style | None = None,
) -> Path:
    """Write editable Typst markup, copying referenced media to a sidecar directory."""
    output.parent.mkdir(parents=True, exist_ok=True)
    assets = AssetCollector(book, output, assets_dir)
    justified = str(DEFAULT_BODY_ALIGNMENT == "justify").lower()
    parts: list[str] = [f"#set par(justify: {justified})"]
    margins = STYLE_MARGINS_CM.get(style) if style is not None else None
    if margins is not None:
        top, bottom, left, right = margins
        parts.append(
            f"#set page(margin: (top: {top}cm, bottom: {bottom}cm,"
            f" left: {left}cm, right: {right}cm))"
        )
    cover = assets.cover()
    if cover:
        parts.append(f"#image({_string_literal(cover)})")
    centered = style is not None and not title_is_left(style)
    if book.title:
        title_line = "= " + _markup_escape(book.title)
        parts.append(f"#align(center)[{title_line}]" if centered else title_line)
    if book.author:
        author_line = "_" + _markup_escape(book.author) + "_"
        parts.append(f"#align(center)[{author_line}]" if centered else author_line)
    for chapter in book.chapters:
        heading = chapter_heading(chapter)
        if heading:
            parts.append("\n= " + _markup_escape(heading))
        body = html_body(chapter.html)
        blocks = walk_blocks(body, _block_handlers(assets), on_text=_text, join_unhandled=True)
        for value in blocks:
            rendered = value.strip()
            if rendered:
                parts.append(rendered)
    output.write_text("\n\n".join(parts).rstrip() + "\n", encoding="utf-8", newline="")
    return output


__all__ = ["write_typst"]
