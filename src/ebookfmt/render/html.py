"""Paged HTML/PDF rendering with Manning and O'Reilly layouts."""

from __future__ import annotations

import html
import re
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from bs4 import BeautifulSoup, Tag
from weasyprint import HTML

from ..config import STYLE_ATTACHMENT_RIGHT_CM, STYLE_MARGINS_CM, PageSize, Style
from ..ingest.text import canonical_lang, looks_like_prose
from ..model import Book, Chapter, CodeBlock, TocEntry
from ..progress import (
    STAGE_ATTACHMENTS,
    STAGE_HTML,
    STAGE_LAYOUT,
    STAGE_PDF,
    STAGE_VERIFY,
    ProgressCallback,
    emit,
)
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


def _find_equation_label(container: Tag) -> tuple[Tag | None, str]:
    for node in container.find_all(["p", "div", "span"]):
        text = _equation_label(node)
        if text:
            return node, text
    return None, ""


def _is_inline_math(node: Tag) -> bool:
    classes = " ".join(str(name) for name in node.get("class", [])).lower()
    return "inline" in classes


def _normalise_math(
    soup: BeautifulSoup,
    container: Tag,
    content: Tag,
    label_node: Tag | None,
    label_text: str,
) -> None:
    if container.name == "figure":
        figure = container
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

        if not label_text:
            return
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
        return

    # A non-figure display equation (for example Wiley's
    # ``div.informalEquation``) becomes the same normalised figure structure.
    figure = soup.new_tag("figure")
    _add_class(figure, "math-figure")
    figcaption = soup.new_tag("figcaption")
    if label_text:
        spacer = soup.new_tag("span")
        spacer["class"] = ["math-spacer"]
        figcaption.append(spacer)
    image_para = soup.new_tag("p")
    _add_class(image_para, "math-image")
    image_para.append(content.extract())
    figcaption.append(image_para)
    if label_text:
        label_para = soup.new_tag("p")
        _add_class(label_para, "math-label")
        label_para.string = label_text
        figcaption.append(label_para)
        if label_node is not None:
            label_node.decompose()
    figure.append(figcaption)
    container.replace_with(figure)


def _prepare_math(soup: BeautifulSoup) -> None:
    """Normalise display equations so equations centre and numbers right-align.

    Publisher EPUBs use several conventions (``figure.BS_math``,
    ``p.BS_mathImage``/``p.BS_mathLabel``, ``div.informalEquation`` with an
    ``equationNumber`` span, MathML, or a figure containing only an image and a
    parenthesised number).  All become ``figure.math-figure`` with
    ``.math-image`` and ``.math-label`` cells.  Inline math is left alone.
    """
    for figure in list(soup.find_all("figure")):
        content = _math_content(figure)
        if content is None or _is_inline_math(figure):
            continue
        label_node, label_text = _find_equation_label(figure)
        is_math = _is_math_class(figure) or _is_math_class(content) or content.name == "math"
        if not is_math and label_text:
            parts = len(figure.find_all("img")) + len(figure.find_all("math"))
            if parts == 1 and _text(figure) == label_text:
                is_math = True
        if is_math:
            _normalise_math(soup, figure, content, label_node, label_text)

    for node in list(soup.find_all(["div", "p"])):
        if node.parent is None or node.find_parent("figure", class_="math-figure"):
            continue
        if _is_inline_math(node):
            continue
        content = _math_content(node)
        if content is None or node.find(["figure", "table"]) is not None:
            continue
        parts = len(node.find_all("img")) + len(node.find_all("math"))
        if parts != 1:
            continue
        label_node, label_text = _find_equation_label(node)
        text = _text(node)
        is_math = _is_math_class(node)
        if not is_math and label_text and text == label_text:
            # Structural fallback for a class-stripped display equation.
            is_math = True
        if not is_math:
            continue
        if label_text:
            if text != label_text:
                continue
        elif text:
            continue
        _normalise_math(soup, node, content, label_node, label_text)


def _prepare_images(soup: BeautifulSoup) -> None:
    for img in list(soup.find_all("img")):
        if img.find_parent("figure"):
            continue
        figure = soup.new_tag("figure")
        figure["class"] = ["figure"]
        img.wrap(figure)


def _prepare_mathml_blocks(soup: BeautifulSoup) -> None:
    """Render block MathML as wrappable centred text.

    WeasyPrint does not lay out all MathML tables; without this, a long
    formula becomes one unbreakable line and runs off the page.
    """
    for math in list(soup.find_all("math")):
        if str(math.get("display", "")).lower() != "block":
            continue
        text = _text(math)
        if not text:
            continue
        block = soup.new_tag("span")
        block["class"] = ["math-block"]
        block.string = text
        math.replace_with(block)


def _normalise_nbsp(soup: BeautifulSoup) -> None:
    """Turn non-breaking spaces into normal spaces so long lines can wrap."""
    for node in soup.find_all(string=True):
        if "\u00a0" in str(node):
            node.replace_with(str(node).replace("\u00a0", " "))


def _prepare_link_rows(soup: BeautifulSoup) -> None:
    """Let dense rows of navigation links wrap instead of overflowing.

    Indexes often separate dozens of links with non-breaking spaces, making the
    whole row one unbreakable word.  Normal spaces restore normal line breaking.
    """
    for node in list(soup.find_all(["p", "div"])):
        links = node.find_all("a")
        if len(links) < 6:
            continue
        text = _text(node)
        link_text = " ".join(_text(link) for link in links)
        if len(text) > len(link_text) + 20:
            continue
        for text_node in node.find_all(string=True):
            if "\u00a0" in str(text_node):
                text_node.replace_with(str(text_node).replace("\u00a0", " "))
        _add_class(node, "link-row")


CODE_LINE_START_RE = re.compile(
    r"^(?:struct|class|def|fn|fun|impl|import|from|return|yield|raise|for|if|"
    r"else|elif|while|switch|case|pass|break|continue|with|as|except|finally|"
    r"assert|del|global|nonlocal|lambda|public|private|protected|static|void|"
    r"int|float|double|char|bool|string|list|dict|var|let|const|async|await|"
    r"function|new|delete|try|catch|throw|#include|#define|//|/\*|\*/|@)"
)
CODE_PUNCT_RE = re.compile(r"[{}();=<>]")
CODE_CLASS_RE = re.compile(r"(?:^|[-_])(?:code|source|listing|program)(?:$|[-_])", re.I)


def _code_class_density(node: Tag) -> float:
    total = len(node.get_text(strip=True))
    if not total:
        return 0.0
    code_chars = 0
    for tag in node.find_all(True):
        classes = " ".join(str(name) for name in tag.get("class", []))
        if CODE_CLASS_RE.search(classes):
            code_chars += len(tag.get_text(strip=True))
    return min(1.0, code_chars / total)


def _code_continuation(node: Tag) -> bool:
    text = node.get_text()
    stripped = text.strip()
    if not stripped:
        return True
    if _code_paragraph(node):
        return True
    if looks_like_prose(stripped):
        return False
    leading = len(text) - len(text.lstrip(" \t"))
    if leading >= 2:
        return True
    if re.match(r"^[fF]?[\"']", stripped) or stripped[:1] in ")]}":
        return True
    return stripped.endswith((",", "\\"))


def _code_paragraph(node: Tag) -> bool:
    text = node.get_text()
    stripped = text.strip()
    if not stripped:
        return False
    if _code_class_density(node) >= 0.6:
        return True
    leading = len(text) - len(text.lstrip(" \t"))
    if leading >= 4:
        return True
    if CODE_LINE_START_RE.match(stripped):
        return True
    if stripped[0] in ")]}":
        return True
    if re.match(r"^[A-Za-z_][\w.]*\(", stripped):
        return True
    if re.match(r"^[A-Za-z_][\w, .\[\]'\"]*\s*=\s*\S", stripped) and len(stripped.split()) <= 12:
        return True
    return stripped.endswith((";", "{", "}")) and bool(CODE_PUNCT_RE.search(stripped))


FLATTENED_CODE_START_RE = re.compile(r"^(?:#include|#define)\b")
C_CODE_KEYWORD_RE = re.compile(
    r"\s+(?=(?:#include|#define|void|int|float|double|char|bool|class|struct|"
    r"public:|private:|protected:|for|while|if|else|return|switch|case|break|"
    r"continue|std::|using|namespace)\b)"
)


def _reflow_c_code(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+(?=(?:#include|#define|//))", "\n", text)
    text = re.sub(r"([;{}]) ", r"\1\n", text)
    text = C_CODE_KEYWORD_RE.sub("\n", text)
    lines: list[str] = []
    level = 0
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        pieces = [line]
        if line.startswith("//"):
            pieces = re.split(
                r"\s+(?=(?:[A-Za-z_]\w*\s*\([^;{}]*\)\s*[;{]|[{};]))",
                line,
                maxsplit=1,
            )
        for piece in pieces:
            piece = piece.strip()
            if not piece:
                continue
            if piece.startswith("}"):
                level = max(0, level - 1)
            lines.append("    " * level + piece)
            if piece.endswith("{"):
                level += 1
    return "\n".join(lines)


def _prepare_flattened_c_code(soup: BeautifulSoup) -> None:
    """Rebuild C/C++ code that a publisher flattened into one paragraph."""
    for para in list(soup.find_all("p")):
        if para.find_parent("div", class_="code-block"):
            continue
        text = _text(para)
        if not FLATTENED_CODE_START_RE.match(text):
            continue
        if text.count(";") + text.count("{") + text.count("}") < 2:
            continue
        wrapper = soup.new_tag("div")
        wrapper["class"] = ["code-block"]
        wrapper["data-lang"] = "C++"
        pre = soup.new_tag("pre")
        code = soup.new_tag("code")
        code.string = _reflow_c_code(text)
        pre.append(code)
        wrapper.append(pre)
        para.replace_with(wrapper)


def _prepare_code_runs(soup: BeautifulSoup) -> None:
    """Rejoin code that a publisher split into one paragraph per visual line."""
    for parent in list(soup.find_all(["div", "section", "body"])):
        children = parent.find_all(recursive=False)
        runs: list[list[Tag]] = []
        i = 0
        while i < len(children):
            child = children[i]
            if child.name != "p" or not _code_paragraph(child):
                i += 1
                continue
            run = [child]
            j = i + 1
            while j < len(children):
                nxt = children[j]
                if nxt.name != "p":
                    break
                if not nxt.get_text(strip=True):
                    run.append(nxt)
                    j += 1
                    continue
                if _code_paragraph(nxt):
                    run.append(nxt)
                    j += 1
                    continue
                if sum(1 for item in run if item.get_text(strip=True)) >= 2 and _code_continuation(
                    nxt
                ):
                    run.append(nxt)
                    j += 1
                    continue
                break
            if sum(1 for item in run if item.get_text(strip=True)) >= 3:
                runs.append(run)
            i = j
        for run in runs:
            code_text = "\n".join(item.get_text().rstrip() for item in run).strip("\n")
            wrapper = soup.new_tag("div")
            wrapper["class"] = ["code-block"]
            wrapper["data-lang"] = detect_language(code_text)
            pre = soup.new_tag("pre")
            code = soup.new_tag("code")
            code.string = code_text
            pre.append(code)
            wrapper.append(pre)
            run[0].insert_before(wrapper)
            for item in run:
                item.decompose()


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
    _prepare_code_runs(soup)
    _prepare_flattened_c_code(soup)
    _strip_attrs(soup)
    _prepare_mathml_blocks(soup)
    _normalise_nbsp(soup)
    _prepare_link_rows(soup)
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
    included = [chapter for chapter in book.chapters if chapter.include_in_toc]
    if not included:
        return ""
    rows = ['<nav class="toc-page"><h1>Contents</h1><ul>']
    for chapter in included:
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


def render_book(
    book: Book,
    output: Path,
    options: RenderOptions | None = None,
    *,
    progress: ProgressCallback | None = None,
) -> RenderResult:
    options = options or RenderOptions()
    workdir = book.workdir
    if workdir is None:
        raise ValueError("Book.workdir is required for rendering")
    workdir.mkdir(parents=True, exist_ok=True)
    output.parent.mkdir(parents=True, exist_ok=True)

    emit(progress, STAGE_HTML, started=True)
    html_began = time.monotonic()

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
        heading = (
            f'<div class="chapter-head">{label}<h1>{html.escape(chapter.title)}</h1></div>'
            if chapter.title
            else (f'<div class="chapter-head">{label}</div>' if label else "")
        )
        body_parts.append(
            f'<section class="chapter" id="{chapter.anchor}">{heading}{content}</section>'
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
    emit(
        progress,
        STAGE_HTML,
        detail=f"{len(book.chapters)} chapters",
        elapsed=time.monotonic() - html_began,
    )

    emit(progress, STAGE_LAYOUT, started=True, detail="WeasyPrint")
    layout_began = time.monotonic()
    rendered = HTML(string=document, base_url=str(workdir) + "/").render()
    emit(
        progress,
        STAGE_LAYOUT,
        detail=f"{len(rendered.pages)} pages",
        elapsed=time.monotonic() - layout_began,
    )

    emit(progress, STAGE_PDF, started=True)
    pdf_began = time.monotonic()
    rendered.write_pdf(output)
    emit(
        progress,
        STAGE_PDF,
        detail=output.name,
        elapsed=time.monotonic() - pdf_began,
    )

    if options.attachments and all_blocks:
        from .attachments import add_code_attachments

        emit(progress, STAGE_ATTACHMENTS, started=True)
        attachments_began = time.monotonic()
        add_code_attachments(
            output,
            rendered,
            all_blocks,
            right_margin_cm=STYLE_ATTACHMENT_RIGHT_CM[options.style],
        )
        emit(
            progress,
            STAGE_ATTACHMENTS,
            detail=f"{len(all_blocks)} code blocks",
            elapsed=time.monotonic() - attachments_began,
        )

    verification = None
    if options.verify:
        from ..verify import Margins, verify_pdf

        emit(progress, STAGE_VERIFY, started=True)
        verify_began = time.monotonic()
        margins = Margins(*STYLE_MARGINS_CM[options.style])
        verification = verify_pdf(output, margins=margins, strict_media=True)
        emit(
            progress,
            STAGE_VERIFY,
            detail="ok" if verification.ok else "issues found",
            elapsed=time.monotonic() - verify_began,
        )
        if options.strict and not verification.ok and not options.defer_strict:
            from ..errors import VerificationError

            raise VerificationError(verification.summary())

    toc_entries = (
        0 if options.no_toc else sum(1 + len(c.toc) for c in book.chapters if c.include_in_toc)
    )
    return RenderResult(
        pdf=output,
        pages=len(rendered.pages),
        toc_entries=toc_entries,
        code_blocks=all_blocks,
        verification=verification,
        warnings=book.warnings,
    )
