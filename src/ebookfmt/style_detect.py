"""Infer a layout template from publisher and source metadata."""

from __future__ import annotations

import re

from .config import Style
from .model import Book

# Ordered most-specific first.  The patterns are deliberately publisher-oriented;
# a match on a description mentioning another publisher is used only as a last
# resort after publisher, title and path metadata have been checked.
_STYLE_PATTERNS: tuple[tuple[Style, re.Pattern[str]], ...] = (
    (Style.MANNING, re.compile(r"\bmanning\b|\bin action\b", re.I)),
    (Style.OREILLY, re.compile(r"\bo[’']?reilly\b", re.I)),
    (Style.PACKT, re.compile(r"\bpackt\b", re.I)),
    (Style.BPB, re.compile(r"\bbpb\b", re.I)),
    (Style.RHEINWERK, re.compile(r"\brheinwerk\b", re.I)),
    (Style.WILEY, re.compile(r"\bwiley(?:-blackwell)?|\bjohn wiley\b", re.I)),
    (Style.CRC, re.compile(r"\bcrc press\b|\btaylor\s*&\s*francis\b|\bcrc\b", re.I)),
    (Style.IOP, re.compile(r"\biop publishing\b|\binstitute of physics\b|\biop\b", re.I)),
    (Style.LEANPUB, re.compile(r"\bleanpub\b", re.I)),
    (Style.ZAVORA, re.compile(r"\bzavora\b", re.I)),
)


def _match(text: str) -> Style | None:
    if not text:
        return None
    for style, pattern in _STYLE_PATTERNS:
        if pattern.search(text):
            return style
    return None


def detect_style(book: Book) -> Style | None:
    """Return the best inferred style, or ``None`` when detection is unsure.

    Publisher metadata wins.  The title, author, source filename and the
    remaining embedded metadata are fallbacks for EPUBs with incomplete OPF
    records or for HTML/Markdown inputs where no publisher field exists.
    """
    publisher_fields = [book.publisher]
    for key, value in book.metadata.items():
        lower = key.lower()
        if "publisher" in lower or "rights" in lower:
            publisher_fields.append(value)
    found = _match(" ".join(publisher_fields))
    if found is not None:
        return found

    identity = [
        book.title,
        book.subtitle,
        book.author,
        str(book.source_path) if book.source_path else "",
        book.source_format,
    ]
    found = _match(" ".join(identity))
    if found is not None:
        return found

    details = [book.copyright_text, *book.metadata.values()]
    return _match(" ".join(details))
