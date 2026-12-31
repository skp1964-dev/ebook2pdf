"""Open XML (DOCX) serialization for the normalized book model."""

from __future__ import annotations

import re
from pathlib import Path

from bs4 import BeautifulSoup, NavigableString, Tag
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Inches, Pt

from ..config import STYLE_MARGINS_CM, Style
from ..model import Book
from .common import chapter_heading, find_asset, html_body

BODY_FONT = "Liberation Serif"
CODE_FONT = "Liberation Mono"
BODY_SIZE = 12
HEADING_SIZE = 14


def _set_font(style, *, name: str, size: int, bold: bool | None = None) -> None:
    style.font.name = name
    style.font.size = Pt(size)
    if bold is not None:
        style.font.bold = bold


def _apply_page_margins(doc, style: Style | None) -> None:
    """Set the publisher-style page margins on every section of the document."""
    if style is None:
        return
    margins = STYLE_MARGINS_CM.get(style)
    if margins is None:
        return
    top, bottom, left, right = margins
    for section in doc.sections:
        section.top_margin = Cm(top)
        section.bottom_margin = Cm(bottom)
        section.left_margin = Cm(left)
        section.right_margin = Cm(right)


def _title_alignment(style: Style | None) -> WD_ALIGN_PARAGRAPH:
    """Title-page alignment: O'Reilly and Rheinwerk set theirs left, all else centered."""
    if style in (Style.OREILLY, Style.RHEINWERK):
        return WD_ALIGN_PARAGRAPH.LEFT
    return WD_ALIGN_PARAGRAPH.CENTER


def _add_inline(
    paragraph,
    node: Tag | BeautifulSoup,
    book: Book,
    assets_dir: Path | None,
    *,
    bold: bool = False,
    italic: bool = False,
    code: bool = False,
    superscript: bool = False,
    subscript: bool = False,
    skip_lists: bool = False,
) -> None:
    """Append HTML inline content while retaining common character styling."""
    for child in node.children:
        if isinstance(child, NavigableString):
            text = re.sub(r"\s+", " ", str(child))
            if not text:
                continue
            run = paragraph.add_run(text)
            run.font.name = CODE_FONT if code else BODY_FONT
            run.font.size = Pt(9 if code else BODY_SIZE)
            run.bold = bold or None
            run.italic = italic or None
            run.font.superscript = superscript
            run.font.subscript = subscript
            continue

        if not isinstance(child, Tag):
            continue
        name = child.name.lower()
        if skip_lists and name in {"ul", "ol"}:
            continue
        if name == "br":
            paragraph.add_run().add_break()
        elif name == "img":
            src = child.get("src")
            asset = find_asset(book, str(src), assets_dir) if src else None
            if asset is not None:
                paragraph.add_run().add_picture(asset, width=Inches(5.5))
        elif name == "math":
            math_text = _math_text(child).strip()
            if math_text:
                run = paragraph.add_run(f" {math_text} ")
                run.font.name = CODE_FONT
                run.font.size = Pt(9)
        else:
            _add_inline(
                paragraph,
                child,
                book,
                assets_dir,
                bold=bold or name in {"b", "strong"},
                italic=italic or name in {"i", "em"},
                code=code or name in {"code", "kbd", "samp"},
                superscript=superscript or name == "sup",
                subscript=subscript or name == "sub",
                skip_lists=skip_lists,
            )


def _add_list(doc, node: Tag, book: Book, assets_dir: Path | None, level: int = 0) -> None:
    list_kind = "Number" if node.name.lower() == "ol" else "Bullet"
    style_name = f"List {list_kind}" if level == 0 else f"List {list_kind} {min(level + 1, 3)}"
    for item in node.find_all("li", recursive=False):
        paragraph = doc.add_paragraph(style=style_name)
        _add_inline(paragraph, item, book, assets_dir, skip_lists=True)

        # Only recurse into lists owned by this item. Lists inside a nested list
        # are handled when that list's own items are rendered.
        for nested_list in item.find_all(["ul", "ol"]):
            ancestor = nested_list.parent
            while ancestor is not item and isinstance(ancestor, Tag):
                if ancestor.name.lower() in {"ul", "ol"}:
                    break
                ancestor = ancestor.parent
            else:
                _add_list(doc, nested_list, book, assets_dir, level + 1)


def _add_table(doc, node: Tag, book: Book, assets_dir: Path | None) -> None:
    rows = node.find_all("tr")
    if not rows:
        return
    row_cells = [row.find_all(["th", "td"], recursive=False) for row in rows]
    columns = max((len(cells) for cells in row_cells), default=0)
    if not columns:
        return
    table = doc.add_table(rows=len(row_cells), cols=columns)
    table.style = "Table Grid"
    for row_index, cells in enumerate(row_cells):
        for column_index, cell_node in enumerate(cells):
            cell = table.cell(row_index, column_index)
            paragraph = cell.paragraphs[0]
            _add_inline(paragraph, cell_node, book, assets_dir, bold=cell_node.name == "th")


def _math_text(node: Tag) -> str:
    """Extract readable text content from a MathML element.

    Skips ``<annotation>`` (LaTeX source duplicate) and ``<semantics>``
    wrappers so only the presentation MathML is rendered once.
    """
    parts: list[str] = []
    for child in node.children:
        if isinstance(child, NavigableString):
            text = str(child).strip()
            if text:
                parts.append(text)
        elif isinstance(child, Tag):
            name = child.name.lower()
            if name == "annotation":
                continue  # LaTeX source duplicate, skip
            if name == "semantics":
                parts.append(_math_text(child))
                continue
            if name in {"mi", "mn", "mo", "mtext"}:
                parts.append(child.get_text(" ", strip=True))
            elif name == "mspace":
                parts.append(" ")
            else:
                parts.append(_math_text(child))
    return " ".join(parts)


def _add_math_paragraph(doc, node: Tag, book: Book, assets_dir: Path | None) -> None:
    """Render a MathML <math> block as a centered equation paragraph."""
    text = _math_text(node).strip()
    if not text:
        text = node.get_text(" ", strip=True)
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.space_before = Pt(8)
    paragraph.paragraph_format.space_after = Pt(8)
    run = paragraph.add_run(text)
    run.font.name = CODE_FONT
    run.font.size = Pt(10)


def _render_blocks(
    doc,
    node: Tag | BeautifulSoup,
    book: Book,
    assets_dir: Path | None,
    *,
    chapter_title: str = "",
) -> None:
    for child in node.children:
        if not isinstance(child, Tag):
            continue
        name = child.name.lower()
        if name == "math":
            _add_math_paragraph(doc, child, book, assets_dir)
        elif name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            text = child.get_text(" ", strip=True)
            if text and text.casefold() != chapter_title.casefold():
                source_level = int(name[1])
                paragraph = doc.add_heading(text, level=min(source_level + 1, 9))
                paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
        elif name == "p":
            paragraph = doc.add_paragraph()
            _add_inline(paragraph, child, book, assets_dir)
        elif name in {"ul", "ol"}:
            _add_list(doc, child, book, assets_dir)
        elif name == "pre":
            paragraph = doc.add_paragraph(style="No Spacing")
            paragraph.paragraph_format.left_indent = Inches(0.25)
            paragraph.paragraph_format.space_before = Pt(5)
            paragraph.paragraph_format.space_after = Pt(7)
            run = paragraph.add_run(child.get_text().strip("\n"))
            run.font.name = CODE_FONT
            run.font.size = Pt(9)
        elif name == "blockquote":
            paragraph = doc.add_paragraph()
            paragraph.paragraph_format.left_indent = Inches(0.3)
            paragraph.paragraph_format.right_indent = Inches(0.2)
            _add_inline(paragraph, child, book, assets_dir, italic=True)
        elif name == "table":
            _add_table(doc, child, book, assets_dir)
        elif name == "img":
            paragraph = doc.add_paragraph()
            _add_inline(paragraph, child, book, assets_dir)
        elif name in {"hr", "script", "style"}:
            continue
        else:
            _render_blocks(doc, child, book, assets_dir, chapter_title=chapter_title)


def write_docx(
    book: Book,
    output: Path,
    *,
    assets_dir: Path | None = None,
    style: Style | None = None,
) -> Path:
    """Write a styled, editable DOCX document from a book model."""
    output.parent.mkdir(parents=True, exist_ok=True)
    doc = Document()
    _apply_page_margins(doc, style)

    normal = doc.styles["Normal"]
    _set_font(normal, name=BODY_FONT, size=BODY_SIZE)
    normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.15

    for level in range(1, 10):
        heading_style = doc.styles[f"Heading {level}"]
        _set_font(heading_style, name=BODY_FONT, size=HEADING_SIZE, bold=True)
        heading_style.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
        heading_style.paragraph_format.keep_with_next = True
        heading_style.paragraph_format.space_before = Pt(12 if level == 1 else 8)
        heading_style.paragraph_format.space_after = Pt(5)

    title_align = _title_alignment(style)
    title_style = doc.styles["Title"]
    _set_font(title_style, name=BODY_FONT, size=20, bold=True)
    title_style.paragraph_format.alignment = title_align
    title_style.paragraph_format.keep_with_next = True

    if book.title:
        paragraph = doc.add_paragraph(book.title, style="Title")
        paragraph.alignment = title_align
    if book.author:
        author = doc.add_paragraph(book.author, style="Subtitle")
        author.alignment = title_align
        for run in author.runs:
            run.font.name = BODY_FONT
            run.font.size = Pt(BODY_SIZE)

    for chapter in book.chapters:
        heading = chapter_heading(chapter)
        if heading:
            paragraph = doc.add_heading(heading, level=1)
            paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
        body = html_body(chapter.html)
        _render_blocks(doc, body, book, assets_dir, chapter_title=heading)

    doc.save(str(output))
    return output


__all__ = ["write_docx"]
