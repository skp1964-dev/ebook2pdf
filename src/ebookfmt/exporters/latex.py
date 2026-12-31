"""Editable LaTeX source generation from normalized chapter HTML."""

from __future__ import annotations

import re
from pathlib import Path

from bs4 import NavigableString, Tag

from ..config import STYLE_MARGINS_CM, Style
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


def _escape(text: str) -> str:
    replacements = {
        "\\": r"\textbackslash{}",
        "{": r"\{",
        "}": r"\}",
        "$": r"\$",
        "&": r"\&",
        "%": r"\%",
        "#": r"\#",
        "_": r"\_",
        "^": r"\textasciicircum{}",
        "~": r"\textasciitilde{}",
    }
    return "".join(replacements.get(char, char) for char in text)


def _inline(node, assets: AssetCollector) -> str:
    if isinstance(node, NavigableString):
        return _escape(re.sub(r"\s+", " ", str(node)))
    if not isinstance(node, Tag):
        return ""
    name = node.name.lower()
    if name == "br":
        return r"\\ "
    if name == "img":
        return _image(node, assets)
    content = "".join(_inline(child, assets) for child in node.children)
    if name in {"b", "strong"}:
        return r"\textbf{" + content + "}"
    if name in {"i", "em", "cite", "dfn"}:
        return r"\emph{" + content + "}"
    if name == "code":
        return r"\texttt{" + content + "}"
    if name == "a":
        href = str(node.get("href") or "").strip()
        if href.startswith(("http://", "https://", "mailto:")):
            return r"\href{" + _escape(href) + "}{" + content + "}"
        return content
    if name == "sup":
        return r"\textsuperscript{" + content + "}"
    if name == "sub":
        return r"\textsubscript{" + content + "}"
    if name in {"s", "del", "strike"}:
        return content
    return content


def _image(node: Tag, assets: AssetCollector) -> str:
    src = str(node.get("src") or "")
    path = assets.image(src)
    if path is None:
        alt = str(node.get("alt") or "").strip()
        return r"\emph{[Image: " + _escape(alt) + "]}" if alt else ""
    return r"\includegraphics[width=\linewidth,keepaspectratio]{" + _escape(path) + "}"


def _list(node: Tag, assets: AssetCollector) -> str:
    ordered = node.name.lower() == "ol"
    environment = "enumerate" if ordered else "itemize"
    parts = [rf"\begin{{{environment}}}"]
    for item in node.find_all("li", recursive=False):
        inline: list[str] = []
        nested: list[str] = []
        for child in item.children:
            if isinstance(child, Tag) and child.name.lower() in {"ul", "ol"}:
                nested.append(_list(child, assets))
            elif isinstance(child, Tag) and child.name.lower() in {"p", "div"}:
                inline.append("".join(_inline(part, assets) for part in child.children))
            else:
                inline.append(_inline(child, assets))
        parts.append(r"\item " + "".join(inline).strip())
        parts.extend(nested)
    parts.append(rf"\end{{{environment}}}")
    return "\n".join(parts)


def _table(node: Tag, assets: AssetCollector) -> str:
    rows = node.find_all("tr")
    cells_by_row = [row.find_all(["th", "td"], recursive=False) for row in rows]
    columns = max((len(row) for row in cells_by_row), default=0)
    if not columns:
        return ""
    column_spec = "|" + "|".join("X" for _ in range(columns)) + "|"
    parts = [
        r"\begin{center}",
        r"\small",
        rf"\begin{{tabularx}}{{\linewidth}}{{{column_spec}}}",
        r"\hline",
    ]
    for cells in cells_by_row:
        values: list[str] = []
        for index in range(columns):
            content = ""
            if index < len(cells):
                cell = cells[index]
                content = "".join(_inline(child, assets) for child in cell.children).strip()
                if cell.name == "th":
                    content = r"\textbf{" + content + "}"
            values.append(content)
        parts.append(" & ".join(values) + r" \\ \hline")
    parts.extend([r"\end{tabularx}", r"\end{center}"])
    return "\n".join(parts)


def _code_language(node: Tag) -> str:
    code = node.find("code")
    classes = (tag_classes(code) if code else []) + tag_classes(node)
    value = next(
        (item.removeprefix("language-") for item in classes if item.startswith("language-")),
        "",
    )
    aliases = {
        "py": "Python",
        "python": "Python",
        "js": "JavaScript",
        "javascript": "JavaScript",
        "ts": "TypeScript",
        "typescript": "TypeScript",
        "sh": "bash",
        "shell": "bash",
        "bash": "bash",
        "c++": "C++",
        "cpp": "C++",
        "c#": "C",
        "html": "HTML",
        "xml": "XML",
        "css": "CSS",
        "sql": "SQL",
        "json": "",
        "rust": "",
    }
    return aliases.get(value.casefold(), "")


def _text(node: NavigableString) -> str:
    """Render a loose text node as escaped, whitespace-normalized text."""
    text = re.sub(r"\s+", " ", str(node)).strip()
    return _escape(text) if text else ""


def _block_handlers(assets: AssetCollector) -> dict[str, BlockHandler]:
    commands = {
        "h1": "section",
        "h2": "subsection",
        "h3": "subsubsection",
        "h4": "paragraph",
        "h5": "subparagraph",
        "h6": "subparagraph",
    }

    def heading(tag: Tag) -> str:
        content = "".join(_inline(child, assets) for child in tag.children).strip()
        return rf"\{commands[tag.name.lower()]}{{{content}}}"

    def pre(tag: Tag) -> str:
        extension = ".txt"
        code = tag.find("code")
        if code:
            language_class = next(
                (
                    item.removeprefix("language-")
                    for item in tag_classes(code)
                    if item.startswith("language-")
                ),
                "",
            )
            suffix = re.sub(r"[^A-Za-z0-9]+", "", language_class.lower())
            extension = f".{suffix}" if suffix else ".txt"
        filename = assets.code(tag.get_text().rstrip("\n"), extension)
        language = _code_language(tag)
        option = f"[language={{{language}}}]" if language else ""
        return r"\lstinputlisting" + option + "{" + _escape(filename) + "}"

    def blockquote(tag: Tag) -> str:
        content = "\n".join(
            value
            for value in walk_blocks(
                tag, _block_handlers(assets), on_text=_text, join_unhandled=True
            )
            if value.strip()
        )
        return "\\begin{quote}\n" + content + "\n\\end{quote}"

    def figure(tag: Tag) -> str:
        content = "\n".join(
            value
            for value in walk_blocks(
                tag, _block_handlers(assets), on_text=_text, join_unhandled=True
            )
            if value.strip()
        )
        return "\\begin{figure}[htbp]\n\\centering\n" + content + "\n\\end{figure}"

    def inline_block(tag: Tag) -> str:
        content = "".join(_inline(child, assets) for child in tag.children).strip()
        if tag.name.lower() == "figcaption" and content:
            return "\\caption{" + content + "}"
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
        "hr": lambda tag: r"\par\noindent\rule{\linewidth}{0.4pt}",
        "p": inline_block,
        "div": inline_block,
        "section": inline_block,
        "article": inline_block,
        "figure": figure,
        "figcaption": inline_block,
    }


def write_latex(
    book: Book,
    output: Path,
    *,
    assets_dir: Path | None = None,
    style: Style | None = None,
) -> Path:
    """Write editable LaTeX source and copy referenced media/listings beside it."""
    output.parent.mkdir(parents=True, exist_ok=True)
    assets = AssetCollector(book, output, assets_dir)
    author = _escape(book.author)
    title = _escape(book.title)
    parts = [
        r"\documentclass[11pt,oneside]{book}",
        r"\usepackage[utf8]{inputenc}",
        r"\usepackage[T1]{fontenc}",
    ]
    margins = STYLE_MARGINS_CM.get(style) if style is not None else None
    if margins is not None:
        top, bottom, left, right = margins
        parts.append(
            f"\\usepackage[top={top}cm,bottom={bottom}cm,left={left}cm,right={right}cm]{{geometry}}"
        )
    parts.extend(
        [
            r"\usepackage{graphicx}",
            r"\usepackage{hyperref}",
            r"\usepackage{tabularx}",
            r"\usepackage{listings}",
            r"\lstset{basicstyle=\ttfamily\small,breaklines=true,columns=fullflexible}",
            r"\setcounter{secnumdepth}{3}",
            r"\setcounter{tocdepth}{3}",
        ]
    )
    if style is not None and title_is_left(style):
        parts.append("\\title{\\raggedright " + title + "}")
        parts.append("\\author{\\parbox{\\linewidth}{\\raggedright " + author + "}}")
    else:
        parts.append("\\title{" + title + "}")
        parts.append("\\author{" + author + "}")
    parts.extend([r"\begin{document}", r"\maketitle", r"\tableofcontents"])
    cover = assets.cover()
    if cover:
        parts.extend(
            [
                r"\begin{figure}[p]\centering",
                r"\includegraphics[width=0.7\textwidth,height=0.8\textheight,keepaspectratio]{"
                + _escape(cover)
                + "}",
                r"\end{figure}",
            ]
        )
    for chapter in book.chapters:
        heading = chapter_heading(chapter)
        if heading:
            parts.append(r"\chapter{" + _escape(heading) + "}")
        body = html_body(chapter.html)
        blocks = walk_blocks(body, _block_handlers(assets), on_text=_text, join_unhandled=True)
        for value in blocks:
            rendered = value.strip()
            if rendered:
                parts.append(rendered)
    parts.append(r"\end{document}")
    output.write_text("\n\n".join(parts) + "\n", encoding="utf-8", newline="")
    return output


__all__ = ["write_latex"]
