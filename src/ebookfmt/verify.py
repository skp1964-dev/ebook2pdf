"""Margin and media verification for generated PDFs."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

PT_PER_CM = 72.0 / 2.54
TOC_HEADINGS = ("Contents", "Table of Contents", "Table of contents")
EQUATION_LABEL_RE = re.compile(r"^[\(\[]\s*(?:[A-Za-z][.\-])?\d+(?:[.\-]\d+)*[A-Za-z]?\s*[\)\]]$")


@dataclass(slots=True)
class Margins:
    top_cm: float = 2.35
    bottom_cm: float = 2.35
    left_cm: float = 2.0
    right_cm: float = 2.0


@dataclass(slots=True)
class VerifyResult:
    pdf: Path
    pages: int
    margins: Margins
    body_bottom: list[tuple[int, float, str]] = field(default_factory=list)
    beyond_right: list[tuple[int, float, str]] = field(default_factory=list)
    beyond_left: list[tuple[int, float, str]] = field(default_factory=list)
    page_edge: list[tuple[int, str]] = field(default_factory=list)
    media_out: list[tuple[int, str, tuple[float, ...]]] = field(default_factory=list)
    images_outside: int = 0
    drawings_outside: int = 0
    equation_labels: list[tuple[int, float, str]] = field(default_factory=list)
    equation_issues: list[tuple[int, str, float, str]] = field(default_factory=list)
    toc_pages: list[int] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    text_chars: int = 0
    images: int = 0
    strict_media: bool = True

    @property
    def ok(self) -> bool:
        media_bad = self.media_out if self.strict_media else []
        return not (
            self.body_bottom
            or self.beyond_right
            or self.beyond_left
            or self.page_edge
            or media_bad
            or self.equation_issues
        )

    @property
    def media_pages(self) -> list[int]:
        """Pages with at least one image or drawing outside the text box."""
        return sorted({row[0] for row in self.media_out})

    def summary(self) -> str:
        lines = [
            f"PDF: {self.pdf}",
            f"  pages: {self.pages}",
            f"  text box: left={self.margins.left_cm}cm right={self.margins.right_cm}cm "
            f"top={self.margins.top_cm}cm bottom={self.margins.bottom_cm}cm",
            f"  body text below bottom border : {len(self.body_bottom)}",
            f"  text beyond right border      : {len(self.beyond_right)}",
            f"  text left of left border      : {len(self.beyond_left)}",
            f"  spans at/over page edge       : {len(self.page_edge)}",
            f"  images/drawings outside box   : {len(self.media_out)}",
            f"  extracted text characters     : {self.text_chars}",
            f"  images drawn                  : {self.images}",
        ]
        if self.media_out:
            lines.append(f"  images outside box            : {self.images_outside}")
            lines.append(f"  drawings outside box          : {self.drawings_outside}")
            lines.append(f"  pages with media outside      : {self.media_pages[:20]}")
        if self.equation_labels:
            lines.append(f"  equation labels checked       : {len(self.equation_labels)}")
        if self.equation_issues:
            lines.append(f"  equation alignment issues     : {len(self.equation_issues)}")
            for issue in self.equation_issues[:8]:
                lines.append(f"    ! p{issue[0]} equation {issue[1]}: {issue[2:]!r}")
        if self.toc_pages:
            lines.append(f"  contents pages                : {self.toc_pages}")
        if self.warnings:
            lines.append("  warnings:")
            lines.extend(f"    - {w}" for w in self.warnings)
        for label, rows in (
            ("below bottom", self.body_bottom),
            ("beyond right", self.beyond_right),
            ("left of left", self.beyond_left),
            ("page edge", self.page_edge),
            ("media outside", self.media_out),
        ):
            for row in rows[:8]:
                lines.append(f"    ! p{row[0]} {label}: {row[1:]!r}")
        lines.append("RESULT: " + ("OK" if self.ok else "FAIL"))
        return "\n".join(lines)


def _nearby_image(page: pymupdf.Page, bbox: tuple[float, float, float, float]):
    """Largest image on the same equation line, or immediately above it."""
    x0, y0, x1, y1 = bbox
    candidates: list[tuple[int, float, dict]] = []
    for image in page.get_image_info():
        ix0, iy0, ix1, iy1 = image["bbox"]
        overlap = min(iy1, y1) - max(iy0, y0)
        gap_above = y0 - iy1
        gap_below = iy0 - y1
        if overlap >= -2:
            rank = 0
        elif 0 <= gap_above <= 36 or 0 <= gap_below <= 36:
            rank = 1
        else:
            continue
        area = (ix1 - ix0) * (iy1 - iy0)
        candidates.append((rank, -area, image))
    if not candidates:
        return None
    return min(candidates, key=lambda item: (item[0], item[1]))[2]


def verify_pdf(
    path: str | Path,
    *,
    margins: Margins | None = None,
    strict_media: bool = True,
) -> VerifyResult:
    margins = margins or Margins()
    path = Path(path)
    doc = pymupdf.open(path)
    width, height = doc[0].rect.width, doc[0].rect.height
    left = margins.left_cm * PT_PER_CM
    right = width - margins.right_cm * PT_PER_CM
    top = margins.top_cm * PT_PER_CM
    bottom = height - margins.bottom_cm * PT_PER_CM
    tol = 0.5
    # Justified text can overhang the optical margin by a point or two.
    text_tol = 3.0
    result = VerifyResult(
        pdf=path,
        pages=doc.page_count,
        margins=margins,
        strict_media=strict_media,
    )

    for pno in range(doc.page_count):
        page = doc[pno]
        text = page.get_text()
        result.text_chars += len(text)
        first = text.strip().split("\n", 1)[0].strip()
        if first in TOC_HEADINGS:
            result.toc_pages.append(pno + 1)
            numbers = [int(n) for n in re.findall(r"\b(\d{1,4})\b", text)]
            if numbers and all(n == 0 for n in numbers):
                result.warnings.append(f"contents page {pno + 1}: page numbers are all 0")

        result.images += len(page.get_image_info())
        for im in page.get_image_info():
            x0, y0, x1, y1 = im["bbox"]
            if x0 < left - tol or x1 > right + tol or y0 < top - tol or y1 > bottom + tol:
                result.images_outside += 1
                result.media_out.append((pno + 1, "image", tuple(round(v, 1) for v in im["bbox"])))
        for drawing in page.get_drawings():
            x0, y0, x1, y1 = drawing["rect"]
            # Annotation appearance streams can be reported outside the page.
            if x0 > width or y0 > height or x1 < 0 or y1 < 0:
                continue
            if x0 < left - tol or x1 > right + tol or y0 < top - tol or y1 > bottom + tol:
                result.drawings_outside += 1
                result.media_out.append(
                    (pno + 1, "drawing", tuple(round(v, 1) for v in drawing["rect"]))
                )

        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                x0, y0, x1, y1 = line["bbox"]
                line_text = "".join(span["text"] for span in line["spans"]).strip()
                if not line_text:
                    continue
                if EQUATION_LABEL_RE.fullmatch(line_text) and len(line_text) <= 16:
                    result.equation_labels.append((pno + 1, round(x1, 1), line_text))
                    image = _nearby_image(page, (x0, y0, x1, y1))
                    if image is not None:
                        ix0, iy0, ix1, iy1 = image["bbox"]
                        if x1 < right - 6:
                            result.equation_issues.append(
                                (pno + 1, "number", round(x1, 1), line_text)
                            )
                        center = (ix0 + ix1) / 2
                        if abs(center - width / 2) > 8:
                            result.equation_issues.append(
                                (pno + 1, "equation", round(center, 1), line_text)
                            )
                # A line whose top starts in the bottom margin is a footer.
                if y0 >= bottom - 0.5:
                    continue
                for span in line["spans"]:
                    text_value = span["text"].strip()
                    if not text_value:
                        continue
                    if y1 > bottom + text_tol:
                        result.body_bottom.append((pno + 1, round(y1, 1), text_value[:40]))
                    if x1 > right + text_tol:
                        result.beyond_right.append((pno + 1, round(x1, 1), text_value[:40]))
                    if x0 < left - text_tol:
                        result.beyond_left.append((pno + 1, round(x0, 1), text_value[:40]))
                    if x1 > width - 1 or y1 > height - 1 or x0 < 1 or y0 < 1:
                        result.page_edge.append((pno + 1, text_value[:40]))

    return result
