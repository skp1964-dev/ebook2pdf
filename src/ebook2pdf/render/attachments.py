"""Optional save-to-disk attachments for every code panel plus one ZIP."""

from __future__ import annotations

import io
import os
import re
import zipfile
from datetime import datetime
from pathlib import Path

import pymupdf

from ..model import CodeBlock


def _anchor_pages(rendered_doc) -> dict[str, tuple[int, tuple[float, ...]]]:
    pages: dict[str, tuple[int, tuple[float, ...]]] = {}
    for pno, page in enumerate(rendered_doc.pages):
        for name, rect in page.anchors.items():
            if isinstance(name, str) and name.startswith("code-"):
                pages[name] = (pno, rect)
    return pages


def _zip_bytes(blocks: list[CodeBlock], anchors: dict) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        index = [
            "ebook2pdf — code examples",
            f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
            "",
            "Each listing-NNN file corresponds to a code panel in the PDF.",
            "The page number is the PDF page where the panel starts.",
            "",
            "File\tLanguage\tChapter\tPDF page",
            "-" * 72,
        ]
        for block in blocks:
            archive.writestr(block.filename, block.text + "\n")
            info = anchors.get(block.anchor)
            page = info[0] + 1 if info else "?"
            chapter = " ".join(part for part in (block.chapter_label, block.chapter_title) if part)
            index.append(f"{block.filename}\t{block.language}\t{chapter}\t{page}")
        archive.writestr("README.txt", "\n".join(index) + "\n")
    return buffer.getvalue()


def _remove_popup_annots(pdf) -> int:
    """Remove PyMuPDF's automatic /Popup notes from file annotations."""
    removed = 0
    for page in pdf:
        rows = page.annot_xrefs()
        if not rows:
            continue
        keep: list[int] = []
        for xref, typ, _ in rows:
            if typ == pymupdf.PDF_ANNOT_POPUP:
                parent = pdf.xref_get_key(xref, "Parent")
                match = re.search(r"(\d+) 0 R", parent[1] or "")
                if match:
                    pdf.xref_set_key(int(match.group(1)), "Popup", "null")
                removed += 1
            else:
                keep.append(xref)
        if keep:
            pdf.xref_set_key(
                page.xref,
                "Annots",
                "[" + " ".join(f"{x} 0 R" for x in keep) + "]",
            )
        else:
            pdf.xref_set_key(page.xref, "Annots", "null")
    return removed


def add_code_attachments(
    pdf_path: Path,
    rendered_doc,
    blocks: list[CodeBlock],
    *,
    right_margin_cm: float = 2.0,
) -> None:
    """Attach every listing and a combined ZIP to a rendered PDF."""
    anchors = _anchor_pages(rendered_doc)
    zip_data = _zip_bytes(blocks, anchors)
    temp = pdf_path.with_name(pdf_path.stem + ".attachments.tmp.pdf")
    pdf = pymupdf.open(pdf_path)
    added = 0
    for block in blocks:
        info = anchors.get(block.anchor)
        if not info:
            continue
        pno, (x1, y1, _x2, _y2) = info
        page = pdf[pno]
        rendered_page = rendered_doc.pages[pno]
        scale = page.rect.height / rendered_page.height
        y = y1 * scale
        right = page.rect.width - right_margin_cm * 72 / 2.54
        point = pymupdf.Point(right - 22, y + 1)
        hint = (
            f"To save this listing in Okular, right-click the paperclip and "
            f"choose Save '{block.filename}'. In Acrobat/Foxit, click the "
            f"paperclip."
        )
        annot = page.add_file_annot(
            point,
            (block.text + "\n").encode("utf-8"),
            block.filename,
            ufilename=block.filename,
            desc=f"{block.language} listing",
            icon="Paperclip",
        )
        try:
            annot.set_colors(stroke=(0.18, 0.44, 0.62))
            annot.set_info(
                title="Code attachment",
                subject=block.filename,
                content=hint,
            )
            annot.update()
        except Exception:
            pass
        try:
            page.insert_text(
                (right - 54, y + 9),
                "SAVE",
                fontsize=5.2,
                color=(0.18, 0.44, 0.62),
                fontname="helv",
            )
        except Exception:
            pass
        added += 1

    try:
        pdf.embfile_add(
            "code_examples.zip",
            zip_data,
            filename="code_examples.zip",
            desc="All code examples from this PDF",
        )
    except Exception:
        pass

    # Put the "save all" affordance on the title page, found by anchor.
    title_page = 0
    for pno, page in enumerate(rendered_doc.pages):
        if "title-page" in page.anchors:
            title_page = pno
            break
    try:
        page = pdf[title_page]
        width, height = page.rect.width, page.rect.height
        button_width, button_height = 228, 24
        x0 = (width - button_width) / 2
        y0 = height - 112
        rect = pymupdf.Rect(x0, y0, x0 + button_width, y0 + button_height)
        page.draw_rect(
            rect,
            color=(0.18, 0.44, 0.62),
            fill=(0.93, 0.96, 0.99),
            width=0.8,
            radius=0.18,
        )
        page.insert_text(
            (x0 + 10, y0 + 15.8),
            "SAVE ALL CODE EXAMPLES (ZIP)",
            fontsize=7.0,
            color=(0.12, 0.27, 0.38),
            fontname="hebo",
        )
        annot = page.add_file_annot(
            pymupdf.Point(x0 + button_width - 22, y0 + 3),
            zip_data,
            "code_examples.zip",
            desc="All code examples from this PDF",
            icon="Paperclip",
        )
        try:
            annot.set_colors(stroke=(0.18, 0.44, 0.62))
            annot.set_info(
                title="Code attachment",
                subject="code_examples.zip",
                content=(
                    "To save all code examples in Okular, right-click the "
                    "paperclip and choose Save 'code_examples.zip' (or use "
                    "File > Embedded Files). In Acrobat/Foxit, click the "
                    "paperclip."
                ),
            )
            annot.update()
        except Exception:
            pass
    except Exception:
        pass

    _remove_popup_annots(pdf)
    pdf.save(temp, garbage=4, deflate=True)
    pdf.close()
    os.replace(temp, pdf_path)
