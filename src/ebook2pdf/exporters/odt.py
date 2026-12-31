"""Open Document Format (ODT) serialization for the normalized book model."""

from __future__ import annotations

import mimetypes
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from bs4 import NavigableString, Tag

from ..config import STYLE_MARGINS_CM, Style
from ..model import Book
from .common import AssetCollector, chapter_heading, direct_tags, html_body

MIMETYPE = "application/vnd.oasis.opendocument.text"
NS = {
    "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
    "style": "urn:oasis:names:tc:opendocument:xmlns:style:1.0",
    "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
    "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
    "draw": "urn:oasis:names:tc:opendocument:xmlns:drawing:1.0",
    "fo": "urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0",
    "xlink": "http://www.w3.org/1999/xlink",
    "svg": "urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0",
    "dc": "http://purl.org/dc/elements/1.1/",
    "meta": "urn:oasis:names:tc:opendocument:xmlns:meta:1.0",
    "manifest": "urn:oasis:names:tc:opendocument:xmlns:manifest:1.0",
}

for prefix, uri in NS.items():
    ET.register_namespace(prefix, uri)


def _qname(prefix: str, local: str) -> str:
    return f"{{{NS[prefix]}}}{local}"


def _xml(root: ET.Element) -> str:
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True).decode("utf-8")


def _append_text(parent: ET.Element, text: str) -> None:
    value = re.sub(r"\s+", " ", text)
    if not value:
        return
    if len(parent):
        last = parent[-1]
        last.tail = (last.tail or "") + value
    else:
        parent.text = (parent.text or "") + value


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


def _append_image(
    parent: ET.Element,
    src: str,
    assets: AssetCollector,
    image_number: list[int],
) -> None:
    href = assets.image(src)
    if href is None:
        return
    image_number[0] += 1
    frame = ET.SubElement(
        parent,
        _qname("draw", "frame"),
        {
            _qname("draw", "name"): f"Image{image_number[0]}",
            _qname("text", "anchor-type"): "as-char",
            _qname("svg", "width"): "5in",
            _qname("svg", "height"): "3in",
        },
    )
    ET.SubElement(
        frame,
        _qname("draw", "image"),
        {
            _qname("xlink", "href"): href,
            _qname("xlink", "type"): "simple",
            _qname("xlink", "show"): "embed",
            _qname("xlink", "actuate"): "onLoad",
        },
    )


def _append_inline(
    parent: ET.Element,
    node: Tag,
    assets: AssetCollector,
    image_number: list[int],
) -> None:
    for child in node.children:
        if isinstance(child, NavigableString):
            _append_text(parent, str(child))
            continue
        if not isinstance(child, Tag):
            continue

        name = child.name.lower()
        if name == "br":
            ET.SubElement(parent, _qname("text", "line-break"))
        elif name == "img":
            src = child.get("src")
            if src:
                _append_image(parent, str(src), assets, image_number)
        elif name == "math":
            math_text = _math_text(child).strip()
            if math_text:
                _append_text(parent, math_text)
            else:
                _append_text(parent, child.get_text(" ", strip=True))
        elif name in {"strong", "b", "em", "i", "code", "kbd", "samp"}:
            style = {
                "strong": "Strong",
                "b": "Strong",
                "em": "Emphasis",
                "i": "Emphasis",
                "code": "InlineCode",
                "kbd": "InlineCode",
                "samp": "InlineCode",
            }[name]
            span = ET.SubElement(
                parent,
                _qname("text", "span"),
                {_qname("text", "style-name"): style},
            )
            _append_inline(span, child, assets, image_number)
        elif name == "a" and child.get("href"):
            link = ET.SubElement(
                parent,
                _qname("text", "a"),
                {
                    _qname("xlink", "href"): str(child.get("href")),
                    _qname("xlink", "type"): "simple",
                },
            )
            _append_inline(link, child, assets, image_number)
        else:
            _append_inline(parent, child, assets, image_number)
        if child.tail:
            _append_text(parent, str(child.tail))


def _paragraph(
    parent: ET.Element,
    node: Tag,
    assets: AssetCollector,
    image_number: list[int],
    *,
    style: str = "Standard",
) -> ET.Element:
    paragraph = ET.SubElement(
        parent,
        _qname("text", "p"),
        {_qname("text", "style-name"): style},
    )
    _append_inline(paragraph, node, assets, image_number)
    return paragraph


def _render_list(
    parent: ET.Element,
    node: Tag,
    assets: AssetCollector,
    image_number: list[int],
) -> None:
    list_name = "NumberList" if node.name.lower() == "ol" else "BulletList"
    odt_list = ET.SubElement(
        parent,
        _qname("text", "list"),
        {_qname("text", "style-name"): list_name},
    )
    for item in node.find_all("li", recursive=False):
        list_item = ET.SubElement(odt_list, _qname("text", "list-item"))
        paragraph = ET.SubElement(
            list_item,
            _qname("text", "p"),
            {_qname("text", "style-name"): "Standard"},
        )
        for child in item.children:
            if isinstance(child, Tag) and child.name.lower() in {"ul", "ol"}:
                _render_list(list_item, child, assets, image_number)
            elif isinstance(child, Tag):
                _append_inline(paragraph, child, assets, image_number)
                if child.tail:
                    _append_text(paragraph, str(child.tail))
            elif isinstance(child, NavigableString):
                _append_text(paragraph, str(child))


def _render_table(
    parent: ET.Element, node: Tag, assets: AssetCollector, image_number: list[int]
) -> None:
    rows = node.find_all("tr")
    if not rows:
        return
    table = ET.SubElement(
        parent,
        _qname("table", "table"),
        {_qname("table", "name"): f"Table{len(parent) + 1}"},
    )
    row_cells = [row.find_all(["th", "td"], recursive=False) for row in rows]
    columns = max((len(cells) for cells in row_cells), default=0)
    for _ in range(columns):
        ET.SubElement(table, _qname("table", "table-column"))
    for cells in row_cells:
        row = ET.SubElement(table, _qname("table", "table-row"))
        for cell_node in cells:
            cell = ET.SubElement(
                row,
                _qname("table", "table-cell"),
                {_qname("office", "value-type"): "string"},
            )
            _paragraph(
                cell,
                cell_node,
                assets,
                image_number,
                style="Table Heading" if cell_node.name == "th" else "Standard",
            )
        for _ in range(columns - len(cells)):
            ET.SubElement(row, _qname("table", "table-cell"))


def _render_blocks(
    parent: ET.Element,
    node: Tag,
    assets: AssetCollector,
    image_number: list[int],
    *,
    chapter_title: str = "",
) -> None:
    for child in direct_tags(node):
        name = child.name.lower()
        if name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            text = child.get_text(" ", strip=True)
            if text and text.casefold() != chapter_title.casefold():
                level = min(int(name[1]) + 1, 6)
                heading = ET.SubElement(
                    parent,
                    _qname("text", "h"),
                    {
                        _qname("text", "outline-level"): str(level),
                        _qname("text", "style-name"): f"Heading {level}",
                    },
                )
                _append_inline(heading, child, assets, image_number)
        elif name == "p":
            _paragraph(parent, child, assets, image_number)
        elif name in {"ul", "ol"}:
            _render_list(parent, child, assets, image_number)
        elif name == "pre":
            paragraph = ET.SubElement(
                parent,
                _qname("text", "p"),
                {_qname("text", "style-name"): "Code"},
            )
            lines = child.get_text().strip("\n").split("\n")
            for index, line in enumerate(lines):
                if index:
                    ET.SubElement(paragraph, _qname("text", "line-break"))
                _append_text(paragraph, line)
        elif name == "blockquote":
            _paragraph(parent, child, assets, image_number, style="BlockQuote")
        elif name == "table":
            _render_table(parent, child, assets, image_number)
        elif name == "img":
            paragraph = ET.SubElement(
                parent,
                _qname("text", "p"),
                {_qname("text", "style-name"): "Standard"},
            )
            src = child.get("src")
            if src:
                _append_image(paragraph, str(src), assets, image_number)
        elif name == "math":
            paragraph = ET.SubElement(
                parent,
                _qname("text", "p"),
                {_qname("text", "style-name"): "Equation"},
            )
            math_text = _math_text(child).strip()
            if math_text:
                _append_text(paragraph, math_text)
            else:
                _append_text(paragraph, child.get_text(" ", strip=True))
        elif name not in {"hr", "script", "style"}:
            _render_blocks(
                parent,
                child,
                assets,
                image_number,
                chapter_title=chapter_title,
            )


def _write_content_xml(book: Book, assets: AssetCollector) -> str:
    """Build the ODT content.xml document with styled book content."""
    root = ET.Element(
        _qname("office", "document-content"),
        {_qname("office", "version"): "1.2"},
    )
    ET.SubElement(root, _qname("office", "automatic-styles"))
    body = ET.SubElement(root, _qname("office", "body"))
    text_body = ET.SubElement(body, _qname("office", "text"))
    image_number = [0]

    cover = assets.cover()
    if cover:
        paragraph = ET.SubElement(
            text_body,
            _qname("text", "p"),
            {_qname("text", "style-name"): "Standard"},
        )
        image_number[0] += 1
        frame = ET.SubElement(
            paragraph,
            _qname("draw", "frame"),
            {
                _qname("draw", "name"): f"Image{image_number[0]}",
                _qname("text", "anchor-type"): "as-char",
                _qname("svg", "width"): "5in",
                _qname("svg", "height"): "3in",
            },
        )
        ET.SubElement(
            frame,
            _qname("draw", "image"),
            {
                _qname("xlink", "href"): cover,
                _qname("xlink", "type"): "simple",
                _qname("xlink", "show"): "embed",
                _qname("xlink", "actuate"): "onLoad",
            },
        )

    if book.title:
        title = ET.SubElement(
            text_body,
            _qname("text", "h"),
            {
                _qname("text", "outline-level"): "1",
                _qname("text", "style-name"): "Title",
            },
        )
        title.text = book.title
    if book.author:
        author = ET.SubElement(
            text_body,
            _qname("text", "p"),
            {_qname("text", "style-name"): "Subtitle"},
        )
        author.text = book.author

    for chapter in book.chapters:
        heading_text = chapter_heading(chapter)
        if heading_text:
            heading = ET.SubElement(
                text_body,
                _qname("text", "h"),
                {
                    _qname("text", "outline-level"): "1",
                    _qname("text", "style-name"): "Heading 1",
                },
            )
            heading.text = heading_text
        _render_blocks(
            text_body,
            html_body(chapter.html),
            assets,
            image_number,
            chapter_title=heading_text,
        )
    return _xml(root)


def _write_styles_xml(style: Style | None = None) -> str:
    root = ET.Element(
        _qname("office", "document-styles"),
        {_qname("office", "version"): "1.2"},
    )
    fonts = ET.SubElement(root, _qname("office", "font-face-decls"))
    ET.SubElement(
        fonts,
        _qname("style", "font-face"),
        {
            _qname("style", "name"): "Liberation Serif",
            _qname("svg", "font-family"): "Liberation Serif",
        },
    )
    ET.SubElement(
        fonts,
        _qname("style", "font-face"),
        {
            _qname("style", "name"): "Liberation Mono",
            _qname("svg", "font-family"): "Liberation Mono",
        },
    )

    styles = ET.SubElement(root, _qname("office", "styles"))
    default = ET.SubElement(
        styles,
        _qname("style", "default-style"),
        {_qname("style", "family"): "paragraph"},
    )
    ET.SubElement(
        default,
        _qname("style", "paragraph-properties"),
        {
            _qname("fo", "text-align"): "justify",
            _qname("fo", "line-height"): "115%",
        },
    )
    ET.SubElement(
        default,
        _qname("style", "text-properties"),
        {
            _qname("style", "font-name"): "Liberation Serif",
            _qname("fo", "font-size"): "12pt",
        },
    )

    if style is not None:
        margins = STYLE_MARGINS_CM.get(style)
        if margins is not None:
            top, bottom, left, right = margins
            page_layout = ET.SubElement(
                styles,
                _qname("style", "page-layout"),
                {_qname("style", "name"): "pm1"},
            )
            ET.SubElement(
                page_layout,
                _qname("style", "page-layout-properties"),
                {
                    _qname("fo", "margin-top"): f"{top}cm",
                    _qname("fo", "margin-bottom"): f"{bottom}cm",
                    _qname("fo", "margin-left"): f"{left}cm",
                    _qname("fo", "margin-right"): f"{right}cm",
                },
            )

    def paragraph_style(
        name: str,
        *,
        size: int = 12,
        bold: bool = False,
        italic: bool = False,
        align: str | None = None,
        margin_left: str | None = None,
        margin_right: str | None = None,
    ) -> None:
        style = ET.SubElement(
            styles,
            _qname("style", "style"),
            {
                _qname("style", "name"): name,
                _qname("style", "family"): "paragraph",
            },
        )
        paragraph_props = {}
        if align:
            paragraph_props[_qname("fo", "text-align")] = align
        if margin_left:
            paragraph_props[_qname("fo", "margin-left")] = margin_left
        if margin_right:
            paragraph_props[_qname("fo", "margin-right")] = margin_right
        if paragraph_props:
            ET.SubElement(
                style,
                _qname("style", "paragraph-properties"),
                paragraph_props,
            )
        props = {
            _qname("style", "font-name"): "Liberation Serif",
            _qname("fo", "font-size"): f"{size}pt",
        }
        if bold:
            props[_qname("fo", "font-weight")] = "bold"
        if italic:
            props[_qname("fo", "font-style")] = "italic"
        ET.SubElement(style, _qname("style", "text-properties"), props)

    title_align = "start" if style in (Style.OREILLY, Style.RHEINWERK) else "center"
    paragraph_style("Standard", align="justify")
    paragraph_style("Title", size=20, bold=True, align=title_align)
    paragraph_style("Subtitle", size=12, align=title_align)
    for level in range(1, 7):
        paragraph_style(f"Heading {level}", size=14, bold=True, align="start")
    paragraph_style("Table Heading", size=12, bold=True)
    paragraph_style(
        "BlockQuote",
        size=12,
        italic=True,
        margin_left="0.3in",
        margin_right="0.2in",
    )
    paragraph_style("Equation", size=12, align="center")
    code_style = ET.SubElement(
        styles,
        _qname("style", "style"),
        {
            _qname("style", "name"): "Code",
            _qname("style", "family"): "paragraph",
        },
    )
    ET.SubElement(
        code_style,
        _qname("style", "text-properties"),
        {
            _qname("style", "font-name"): "Liberation Mono",
            _qname("fo", "font-size"): "9pt",
        },
    )
    for name, props in (
        ("Strong", {_qname("fo", "font-weight"): "bold"}),
        ("Emphasis", {_qname("fo", "font-style"): "italic"}),
        (
            "InlineCode",
            {
                _qname("style", "font-name"): "Liberation Mono",
                _qname("fo", "font-size"): "9pt",
            },
        ),
    ):
        text_style = ET.SubElement(
            styles,
            _qname("style", "style"),
            {
                _qname("style", "name"): name,
                _qname("style", "family"): "text",
            },
        )
        ET.SubElement(text_style, _qname("style", "text-properties"), props)

    for name, bullet in (("BulletList", "•"), ("NumberList", "1.")):
        list_style = ET.SubElement(
            styles,
            _qname("text", "list-style"),
            {_qname("style", "name"): name},
        )
        tag = "list-level-style-number" if name == "NumberList" else "list-level-style-bullet"
        attrs = {_qname("text", "level"): "1"}
        attrs[_qname("style", "num-format")] = "1" if name == "NumberList" else ""
        attrs[_qname("text", "bullet-char")] = bullet if name == "BulletList" else ""
        ET.SubElement(list_style, _qname("text", tag), attrs)

    ET.SubElement(root, _qname("office", "automatic-styles"))
    master_styles = ET.SubElement(root, _qname("office", "master-styles"))
    if style is not None and STYLE_MARGINS_CM.get(style) is not None:
        ET.SubElement(
            master_styles,
            _qname("style", "master-page"),
            {
                _qname("style", "name"): "Standard",
                _qname("style", "page-layout"): "pm1",
            },
        )
    return _xml(root)


def _write_meta_xml(book: Book) -> str:
    root = ET.Element(
        _qname("office", "document-meta"),
        {_qname("office", "version"): "1.2"},
    )
    meta = ET.SubElement(root, _qname("office", "meta"))
    if book.title:
        ET.SubElement(meta, _qname("dc", "title")).text = book.title
    if book.author:
        ET.SubElement(meta, _qname("dc", "creator")).text = book.author
    ET.SubElement(meta, _qname("meta", "generator")).text = "ebook2pdf"
    return _xml(root)


def _write_manifest_xml(asset_paths: list[str]) -> str:
    root = ET.Element(
        _qname("manifest", "manifest"),
        {_qname("manifest", "version"): "1.2"},
    )
    entries = [
        ("/", MIMETYPE),
        ("content.xml", "text/xml"),
        ("styles.xml", "text/xml"),
        ("meta.xml", "text/xml"),
    ]
    for path in asset_paths:
        media_type = mimetypes.guess_type(path)[0] or "application/octet-stream"
        entries.append((path, media_type))
    for path, media_type in entries:
        ET.SubElement(
            root,
            _qname("manifest", "file-entry"),
            {
                _qname("manifest", "full-path"): path,
                _qname("manifest", "media-type"): media_type,
            },
        )
    return _xml(root)


def write_odt(
    book: Book, output: Path, *, assets_dir: Path | None = None, style: Style | None = None
) -> Path:
    """Write a valid ODT package with styles, metadata and referenced images."""
    output.parent.mkdir(parents=True, exist_ok=True)
    assets = AssetCollector(book, output, assets_dir)
    content_xml = _write_content_xml(book, assets)
    asset_paths = sorted(set(assets._copied.values()))

    with zipfile.ZipFile(output, "w") as archive:
        # ODF requires this first entry to be stored, not compressed.
        archive.writestr("mimetype", MIMETYPE, compress_type=zipfile.ZIP_STORED)
        archive.writestr("content.xml", content_xml, compress_type=zipfile.ZIP_DEFLATED)
        archive.writestr("styles.xml", _write_styles_xml(style), compress_type=zipfile.ZIP_DEFLATED)
        archive.writestr("meta.xml", _write_meta_xml(book), compress_type=zipfile.ZIP_DEFLATED)
        archive.writestr(
            "META-INF/manifest.xml",
            _write_manifest_xml(asset_paths),
            compress_type=zipfile.ZIP_DEFLATED,
        )
        for asset_path in asset_paths:
            archive.write(
                output.parent / asset_path, asset_path, compress_type=zipfile.ZIP_DEFLATED
            )

    return output


__all__ = ["write_odt"]
