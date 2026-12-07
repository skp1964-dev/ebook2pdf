"""Paged HTML/PDF rendering with Manning and O'Reilly layouts."""

from __future__ import annotations

import html
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from bs4 import BeautifulSoup, Tag
from weasyprint import HTML

from ..config import PageSize, Style
from ..ingest.text import canonical_lang
from ..model import Book, Chapter, CodeBlock, TocEntry
from .css import load_css

if TYPE_CHECKING:
    from ..verify import VerifyResult


MEDIA_GUARD_CSS = """
/* Post-render safety net: keep media inside the text box even when a source
   document carries unusually large intrinsic dimensions or nested SVG. */
figure {
    margin-left: 0 !important;
    margin-right: 0 !important;
    max-width: 100% !important;
}
figure img, figure svg, img, svg {
    max-width: 100% !important;
    width: auto !important;
    height: auto !important;
}
figure img, figure svg {
    max-height: 21.5cm !important;
}
table {
    max-width: 100% !important;
}
"""

MATH_GUARD_CSS = """
/* Post-render safety net for equations.  The equation cell spans the full
   text width; equal spacer and number cells keep it optically centred while
   the number sits on the right margin. */
figure.math-figure figcaption {
    display: table !important;
    width: 100% !important;
    table-layout: fixed !important;
}
li figure.math-figure {
    margin-left: -40px !important;
    margin-right: 0 !important;
    max-width: none !important;
}
li li figure.math-figure {
    margin-left: -80px !important;
    margin-right: 0 !important;
    max-width: none !important;
}
li li li figure.math-figure {
    margin-left: -120px !important;
    margin-right: 0 !important;
    max-width: none !important;
}
li li li li figure.math-figure {
    margin-left: -160px !important;
    margin-right: 0 !important;
    max-width: none !important;
}
figure.math-figure .math-spacer {
    display: table-cell !important;
    width: 5em !important;
}
figure.math-figure .math-image {
    display: table-cell !important;
    text-align: center !important;
    vertical-align: middle !important;
}
figure.math-figure .math-label {
    display: table-cell !important;
    width: 5em !important;
    text-align: right !important;
    vertical-align: middle !important;
    white-space: nowrap !important;
}
figure.math-figure .math-image img,
figure.math-figure .math-image svg {
    max-width: 100% !important;
    max-height: 18cm !important;
    width: auto !important;
    height: auto !important;
}
"""


@dataclass(slots=True)
class RenderOptions:
    style: Style = Style.MANNING
    page_size: PageSize = PageSize.A4
    toc_depth: int = 2
    attachments: bool = False
    verify: bool = True
    strict: bool = False
    no_cover: bool = False
    no_toc: bool = False
    media_guard: bool = False
    math_guard: bool = False
    defer_strict: bool = False


@dataclass(slots=True)
class RenderResult:
    pdf: Path
    pages: int
    toc_entries: int
    code_blocks: list[CodeBlock] = field(default_factory=list)
    verification: VerifyResult | None = None
    warnings: list[str] = field(default_factory=list)


def _text(el: Tag) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip()


def _strip_attrs(soup: BeautifulSoup) -> None:
    """Remove publisher CSS while keeping code/table scaffolding classes."""
    allowed_classes = {
        "code-block",
        "code-head",
        "code-lang",
        "data-table",
        "table-figure",
        "figure",
        "math-figure",
        "math-image",
        "math-label",
        "math-spacer",
        "note",
        "bullet-list",
        "lead",
    }
    for el in list(soup.find_all(True)):
        if el.name in ("script", "style", "form", "iframe", "object", "embed"):
            el.decompose()
            continue
        classes = [
            c for c in el.get("class", []) if c in allowed_classes or c.startswith("language-")
        ]
        for attr in ("style", "width", "height", "align", "bgcolor", "color", "face", "size", "id"):
            el.attrs.pop(attr, None)
        el.attrs.pop("class", None)
        if classes:
            el["class"] = classes


def _ensure_code_blocks(
    soup: BeautifulSoup, chapter: Chapter, chapter_number: int, counter: list[int]
) -> list[CodeBlock]:
    blocks: list[CodeBlock] = []
    for div in list(soup.find_all("div", class_="code-block")):
        pre = div.find("pre")
        if pre is None:
            continue
        lang = canonical_lang(div.get("data-lang") or "")
        header = div.find("div", class_="code-head")
        if header is None:
            header = soup.new_tag("div")
            header["class"] = ["code-head"]
            span = soup.new_tag("span")
            span["class"] = ["code-lang"]
            span.string = lang or "Code"
            header.append(span)
            div.insert(0, header)
        if not lang:
            span = header.find("span", class_="code-lang")
            lang = canonical_lang(_text(span) if span else "Code")
        div["data-lang"] = lang
        counter[0] += 1
        anchor = f"code-{counter[0]}"
        div["id"] = anchor
        blocks.append(
            CodeBlock(
                anchor=anchor,
                language=lang or "Code",
                text=pre.get_text().rstrip("\n"),
                filename=f"listing-{counter[0]:03d}.{_ext(lang)}",
                chapter_label=chapter.label,
                chapter_title=chapter.title,
            )
        )
    for pre in list(soup.find_all("pre")):
        if pre.find_parent("div", class_="code-block"):
            continue
        code = pre.find("code")
        classes = (code.get("class", []) if code else []) + pre.get("class", [])
        lang = next(
            (c.removeprefix("language-") for c in classes if c.startswith("language-")),
            "",
        )
        if not lang:
            lang = detect_language(pre.get_text())
        lang = canonical_lang(lang)
        wrapper = soup.new_tag("div")
        wrapper["class"] = ["code-block"]
        wrapper["data-lang"] = lang
        header = soup.new_tag("div")
        header["class"] = ["code-head"]
        span = soup.new_tag("span")
        span["class"] = ["code-lang"]
        span.string = lang
        header.append(span)
        pre.wrap(wrapper)
        wrapper.insert(0, header)
        counter[0] += 1
        anchor = f"code-{counter[0]}"
        wrapper["id"] = anchor
        blocks.append(
            CodeBlock(
                anchor=anchor,
                language=lang,
                text=pre.get_text().rstrip("\n"),
                filename=f"listing-{counter[0]:03d}.{_ext(lang)}",
                chapter_label=chapter.label,
                chapter_title=chapter.title,
            )
        )
    return blocks


def _ext(lang: str) -> str:
    from ..ingest.text import code_extension

    return code_extension(canonical_lang(lang))


def detect_language(text: str) -> str:
    from ..ingest.text import detect_lang

    return detect_lang(text)


def _prepare_tables(soup: BeautifulSoup, chapter_number: int) -> None:
    index = 0
    for table in list(soup.find_all("table")):
        if table.find_parent("figure", class_="table-figure"):
            continue
        index += 1
        table["class"] = ["data-table"]
        caption = table.find("caption")
        title = _text(caption) if caption else f"Table {chapter_number}.{index}"
        if caption:
            caption.decompose()
        figure = soup.new_tag("figure")
        figure["class"] = ["table-figure"]
        cap = soup.new_tag("figcaption")
        cap.string = title
        table.wrap(figure)
        figure.insert(0, cap)


MATH_CLASS_RE = re.compile(
    r"(?:math|equation|formula|mathml|eqn)(?![a-z])|(?<![a-z])eq(?![a-z])", re.I
)
EQUATION_LABEL_RE = re.compile(r"^[\(\[]\s*(?:[A-Za-z][.\-])?\d+(?:[.\-]\d+)*[A-Za-z]?\s*[\)\]]$")


def _add_class(node: Tag, name: str) -> None:
    classes = list(node.get("class", []))
    if name not in classes:
        classes.append(name)
    node["class"] = classes


def _is_math_class(node: Tag) -> bool:
    return any(MATH_CLASS_RE.search(str(name)) for name in node.get("class", []))


def _equation_label(node: Tag) -> str:
    text = _text(node)
    return text if EQUATION_LABEL_RE.fullmatch(text) else ""


def _math_content(figure: Tag) -> Tag | None:
    math = figure.find("math")
    if math is not None:
        return math
    images = figure.find_all("img")
    for image in images:
        parent = image.parent
        if _is_math_class(image) or (isinstance(parent, Tag) and _is_math_class(parent)):
            return image
    return images[0] if images else None


def _prepare_math(soup: BeautifulSoup) -> None:
    """Tag equation figures so equations centre and numbers right-align.

    Publisher EPUBs use several conventions (``figure.BS_math``,
    ``p.BS_mathImage``/``p.BS_mathLabel``, or a figure containing only an
    image and a parenthesised number).  Normalise all of them into
    ``figure.math-figure`` with ``.math-image`` and ``.math-label`` cells.
    """
    for figure in list(soup.find_all("figure")):
        content = _math_content(figure)
        if content is None:
            continue
        label_node = None
        label_text = ""
        for node in figure.find_all(["p", "div", "span"]):
            text = _equation_label(node)
            if text:
                label_node = node
                label_text = text
                break

        is_math = _is_math_class(figure) or _is_math_class(content) or content.name == "math"
        if not is_math and label_text:
            # Structural fallback: exactly one image/math and no other text.
            parts = len(figure.find_all("img")) + len(figure.find_all("math"))
            if parts == 1 and _text(figure) == label_text:
                is_math = True
        if not is_math:
            continue

        _add_class(figure, "math-figure")
        figcaption = figure.find("figcaption")
        if figcaption is None:
            figcaption = soup.new_tag("figcaption")
            for child in list(figure.children):
                figcaption.append(child.extract())
            figure.append(figcaption)

        parent = content.parent
        if isinstance(parent, Tag) and parent.name == "p":
            image_para = parent
        else:
            image_para = soup.new_tag("p")
            content.wrap(image_para)
        _add_class(image_para, "math-image")

        if label_text:
            if label_node is not None and label_node.name == "p":
                label_para = label_node
            elif (
                label_node is not None
                and isinstance(label_node.parent, Tag)
                and label_node.parent.name == "p"
                and _text(label_node.parent) == label_text
            ):
                label_para = label_node.parent
            else:
                label_para = soup.new_tag("p")
                if label_node is not None:
                    label_node.extract()
                label_para.string = label_text
                image_para.insert_after(label_para)
            _add_class(label_para, "math-label")
            if figcaption.find("span", class_="math-spacer") is None:
                spacer = soup.new_tag("span")
                spacer["class"] = ["math-spacer"]
                figcaption.insert(0, spacer)


def _prepare_images(soup: BeautifulSoup) -> None:
    for img in list(soup.find_all("img")):
        if img.find_parent("figure"):
            continue
        figure = soup.new_tag("figure")
        figure["class"] = ["figure"]
        img.wrap(figure)


def _prepare_notes(soup: BeautifulSoup) -> None:
    for quote in list(soup.find_all("blockquote")):
        quote.name = "aside"
        quote["class"] = ["note"]
    for aside in soup.find_all("aside"):
        if "note" not in aside.get("class", []):
            aside["class"] = ["note"]


def _prepare_chapter(
    chapter: Chapter, chapter_number: int, toc_depth: int, counter: list[int]
) -> tuple[str, list[TocEntry], list[CodeBlock]]:
    soup = BeautifulSoup(chapter.html, "lxml")
    _prepare_math(soup)
    _strip_attrs(soup)
    _prepare_images(soup)
    _prepare_tables(soup, chapter_number)
    _prepare_notes(soup)
    blocks = _ensure_code_blocks(soup, chapter, chapter_number, counter)

    chapter.anchor = f"ch{chapter_number}"
    toc: list[TocEntry] = []
    for i, heading in enumerate(soup.find_all("h2"), start=1):
        anchor = f"ch{chapter_number}-s{i}"
        heading["id"] = anchor
        toc.append(TocEntry(2, _text(heading), anchor))
    if toc_depth >= 3:
        for i, heading in enumerate(soup.find_all("h3"), start=1):
            anchor = f"ch{chapter_number}-ss{i}"
            heading["id"] = anchor
            toc.append(TocEntry(3, _text(heading), anchor))
    chapter.toc = toc
    return soup.decode_contents(), toc, blocks


def _cover(book: Book, workdir: Path) -> str:
    if not book.cover_path or not book.cover_path.exists():
        return ""
    target = workdir / "assets" / f"cover{book.cover_path.suffix or '.jpg'}"
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.resolve() != book.cover_path.resolve():
        shutil.copy2(book.cover_path, target)
    return (
        '<section class="cover-page">'
        f'<img src="assets/{html.escape(target.name)}" alt="Cover"/>'
        "</section>"
    )


def _title_page(book: Book) -> str:
    subtitle = f'<p class="tp-sub">{html.escape(book.subtitle)}</p>' if book.subtitle else ""
    author = f'<p class="tp-author">{html.escape(book.author)}</p>' if book.author else ""
    return f"""
<section class="title-page" id="title-page">
  <div class="tp-band"></div>
  <h1 class="tp-title">{html.escape(book.title)}</h1>
  {subtitle}
  <div class="tp-rule"></div>
  {author}
</section>
"""


def _copyright_page(book: Book) -> str:
    text = book.copyright_text.strip()
    if not text:
        return ""
    paragraphs = [html.escape(part.strip()) for part in re.split(r"\n{2,}", text) if part.strip()][
        :8
    ]
    return (
        '<section class="front-page copyright-page"><h2>Copyright</h2>'
        + "".join(f"<p>{p}</p>" for p in paragraphs)
        + "</section>"
    )


def _toc(book: Book) -> str:
    rows = ['<nav class="toc-page"><h1>Contents</h1><ul>']
    for chapter in book.chapters:
        display = f"{chapter.label} · {chapter.title}" if chapter.label else chapter.title
        rows.append(
            f'<li class="toc-l1"><a href="#{chapter.anchor}">'
            f'<span class="toc-title">{html.escape(display)}</span></a></li>'
        )
        for entry in chapter.toc:
            rows.append(
                f'<li class="toc-l{entry.level}"><a href="#{entry.anchor}">'
                f'<span class="toc-title">{html.escape(entry.title)}</span></a></li>'
            )
    rows.append("</ul></nav>")
    return "\n".join(rows)


def render_book(book: Book, output: Path, options: RenderOptions | None = None) -> RenderResult:
    options = options or RenderOptions()
    workdir = book.workdir
    if workdir is None:
        raise ValueError("Book.workdir is required for rendering")
    workdir.mkdir(parents=True, exist_ok=True)
    output.parent.mkdir(parents=True, exist_ok=True)

    counter = [0]
    body_parts = []
    all_blocks: list[CodeBlock] = []
    for number, chapter in enumerate(book.chapters, start=1):
        content, _, blocks = _prepare_chapter(chapter, number, options.toc_depth, counter)
        all_blocks.extend(blocks)
        label = (
            f'<div class="chapter-label">{html.escape(chapter.label)}</div>'
            if chapter.label
            else ""
        )
        body_parts.append(
            f'<section class="chapter" id="{chapter.anchor}">'
            f'<div class="chapter-head">{label}<h1>{html.escape(chapter.title)}</h1></div>'
            f"{content}</section>"
        )
    book.code_blocks = all_blocks

    cover = "" if options.no_cover else _cover(book, workdir)
    toc = "" if options.no_toc else _toc(book)
    css = load_css(options.style, options.page_size)
    if options.media_guard:
        css += MEDIA_GUARD_CSS
    if options.math_guard:
        css += MATH_GUARD_CSS
    document = f"""<!DOCTYPE html>
<html lang="{html.escape(book.language or "en")}">
<head>
<meta charset="utf-8"/>
<title>{html.escape(book.title)}</title>
<meta name="author" content="{html.escape(book.author)}"/>
<meta name="description" content="{html.escape(book.subtitle)}"/>
<style>{css}</style>
</head>
<body>
{cover}
{_title_page(book)}
{_copyright_page(book)}
{toc}
{"".join(body_parts)}
</body>
</html>"""

    (workdir / "book.html").write_text(document, encoding="utf-8")
    rendered = HTML(string=document, base_url=str(workdir) + "/").render()
    rendered.write_pdf(output)

    if options.attachments and all_blocks:
        from .attachments import add_code_attachments

        add_code_attachments(
            output,
            rendered,
            all_blocks,
            right_margin_cm=2.0 if options.style == Style.MANNING else 2.1,
        )

    verification = None
    if options.verify:
        from ..verify import Margins, verify_pdf

        margins = (
            Margins(2.4, 2.4, 2.1, 2.1)
            if options.style == Style.OREILLY
            else Margins(2.35, 2.35, 2.0, 2.0)
        )
        verification = verify_pdf(output, margins=margins, strict_media=True)
        if options.strict and not verification.ok and not options.defer_strict:
            from ..errors import VerificationError

            raise VerificationError(verification.summary())

    toc_entries = 0 if options.no_toc else sum(1 + len(c.toc) for c in book.chapters)
    return RenderResult(
        pdf=output,
        pages=len(rendered.pages),
        toc_entries=toc_entries,
        code_blocks=all_blocks,
        verification=verification,
        warnings=book.warnings,
    )
