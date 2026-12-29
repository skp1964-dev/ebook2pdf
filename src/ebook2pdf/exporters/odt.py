"""Open Document Format (ODT) serialization for the normalized book model.

Generates a minimal ODT file (which is a zipped XML collection) compatible
with LibreOffice and other ODF-compliant readers.
"""

from __future__ import annotations

import shutil
import tempfile
import zipfile
from pathlib import Path

from ..model import Book
from .common import AssetCollector, chapter_heading, html_body


def _escape_odt(text: str) -> str:
    """Escape characters that are special in ODT XML content.

    In ODT content.xml, the ampersand, left angle bracket, and right angle
    bracket must be escaped as entity references.
    """
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _write_content_xml(book: Book, assets: AssetCollector) -> str:
    """Build the ODT content.xml document with chapters, headings, and images."""
    parts: list[str] = []

    # Document title and author from metadata
    title = _escape_odt(book.title or "")
    author = _escape_odt(book.author or "")

    # ODT header: office:document with office:meta and office:text
    parts.append(
        f'<office:document office:name="{title}" office:cversion="1.0" '
        f'office:version="1.2" xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        f'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
        f'xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" '
        f'xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:fo-compatible:1.0">'
    )
    parts.append("  <office:meta>"
    f'    <office:author>{author}</office:author>'
    f'    <office:creation-date>{_escape_odt(str(book.metadata.get("date", "")))}</office:creation-date>'
    f"  </office:meta>")

    # Start office:text body
    parts.append("  <office:text>")

    # Write chapters
    for chapter in book.chapters:
        heading = chapter_heading(chapter)
        if heading:
            h_text = _escape_odt(heading)
            parts.append(f'    <text:h text:outline-level="1">{h_text}</text:h>')
        body = html_body(chapter.html)
        parts.extend(_body_children(body, assets))

    # Close office:text and office:document
    parts.append("  </office:text>")
    parts.append("</office:document>")

    return "\n".join(parts)


def _body_children(node, assets: AssetCollector) -> list[str]:
    """Render HTML nodes into ODT text:children elements.

    Each element type handles its own content directly; no recursive
    child processing is needed since get_text() already extracts all
    descendant text, and find_all() handles nested structures.
    """
    if isinstance(node, str):
        return [f'<text:p>{_escape_odt(node)}</text:p>']

    # This is a simplified handler; in a full implementation we'd parse BS4 Tag
    # But common.html_body returns a Tag, so we handle Tag nodes here.
    result: list[str] = []
    name = getattr(node, "name", "").lower() if hasattr(node, "name") else ""

    if name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
        level = int(name[1])
        outline = min(max(level, 1), 6)
        text = _escape_odt(node.get_text(" ", strip=True))
        result.append(f'<text:h text:outline-level="{outline}">{text}</text:h>')
    elif name in {"p", "div", "section", "article"}:
        text = _escape_odt(node.get_text(" ", strip=True))
        if text:
            result.append(f'<text:p>{text}</text:p>')
    elif name == "ul":
        for li in node.find_all("li", recursive=False):
            item_text = _escape_odt(li.get_text(" ", strip=True))
            result.append(f'<text:list-item>{item_text}</text:list-item>')
    elif name == "ol":
        for i, li in enumerate(node.find_all("li", recursive=False), start=1):
            item_text = _escape_odt(li.get_text(" ", strip=True))
            result.append(f'<text:list-item>{item_text}</text:list-item>')
    elif name == "table":
        rows = node.find_all("tr")
        if not rows:
            return result
        columns = max(len(row.find_all(["th", "td"], recursive=False)) for row in rows)
        if columns == 0:
            return result
        # Start table
        result.append('<text:table office:style-name="table1">')
        for row_idx, row in enumerate(rows):
            cells = row.find_all(["th", "td"], recursive=False)
            # Ensure we have enough cells
            while len(cells) < columns:
                cells.append(None)
            row_parts: list[str] = []
            for cell_idx in range(columns):
                if cell_idx < len(cells) and cells[cell_idx] is not None:
                    cell_text = _escape_odt(cells[cell_idx].get_text(" ", strip=True))
                else:
                    cell_text = ""
                row_parts.append(cell_text)
            result.append(
                f'<table:table-row>{"".join(f"<table:cell>{cell}</table:cell>" for cell in row_parts)}</table:table-row>'
            )
        result.append("</text:table>")
    elif name == "img":
        # Image placeholder – ODT would normally embed the image binary
        alt = str(node.get("alt") or "").strip()
        if alt:
            result.append(f'<text:p>{_escape_odt(alt)}</text:p>')
        else:
            result.append('<text:p>[Image]</text:p>')
    elif name == "br":
        result.append("<text:line-break/>")
    else:
        # Fallback: render inline text
        text = _escape_odt(node.get_text(" ", strip=True)) if hasattr(node, "get_text") else ""
        if text:
            result.append(f'<text:p>{text}</text:p>')

    return result


def write_odt(book: Book, output: Path, *, assets_dir: Path | None = None) -> Path:
    """Write an ODT (LibreOffice) document from a book model.

    The output is a proper .odt zip container with content.xml, meta.xml,
    mimetype, and a minimal directory structure.
    """
    output.parent.mkdir(parents=True, exist_ok=True)

    # Use a temporary directory for ODT construction to avoid conflicts
    # with the output path (e.g., when output stem matches the filename).
    with tempfile.TemporaryDirectory(prefix="ebook2pdf_odt_") as tmp:
        odt_dir = Path(tmp)

        assets = AssetCollector(book, output, assets_dir)
        content_xml = _write_content_xml(book, assets)

        # Minimal ODT directory structure and files
        # mimetype must be first, uncompressed, for ODT validation
        (odt_dir / "mimetype").write_text("application/vnd.oasis.opendocument.text", encoding="ascii")

        # content.xml
        (odt_dir / "content.xml").write_text(content_xml, encoding="utf-8")

        # styles.xml minimal
        (odt_dir / "styles.xml").write_text(
            '<office:styles xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0 '
            'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
            'office:version="1.2"/>',
            encoding="utf-8",
        )

        # meta.xml
        (odt_dir / "meta.xml").write_text(
            '<office:document-meta office:version="1.2" '
            'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/">'
            f'  <office:meta>'
            f'    <dc:title>{_escape_odt(book.title or "")}</dc:title>'
            f'    <dc:creator>{_escape_odt(book.author or "")}</dc:creator>'
            f"  </office:meta>"
            f"</office:document-meta>",
            encoding="utf-8",
        )

        # registry.xml
        (odt_dir / "registry.xml").write_text(
            '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" '
            'office:version="1.0">'
            '  <rootfiles full-path="content.xml" media-type="application/vnd.oasis.opendocument.text-text"/>'
            "</container>",
            encoding="utf-8",
        )

        # Zip it all together as the .odt file
        with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for file in odt_dir.rglob("*"):
                zf.write(file, file.relative_to(odt_dir))

    return output


__all__ = ["write_odt"]