"""Editable LaTeX source generation from normalized chapter HTML."""

from __future__ import annotations

import re
from pathlib import Path

from bs4 import NavigableString, Tag

from ..model import Book
from .common import AssetCollector, chapter_heading, html_body, tag_classes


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


def _blocks(node, assets: AssetCollector) -> str:
    if isinstance(node, NavigableString):
        text = re.sub(r"\s+", " ", str(node)).strip()
        return _escape(text) if text else ""
    if not isinstance(node, Tag):
        return ""
    name = node.name.lower()
    if name in {"ul", "ol"}:
        return _list(node, assets)
    if name == "table":
        return _table(node, assets)
    if name == "pre":
        extension = ".txt"
        code = node.find("code")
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
        filename = assets.code(node.get_text().rstrip("\n"), extension)
        language = _code_language(node)
        option = f"[language={{{language}}}]" if language else ""
        return r"\lstinputlisting" + option + "{" + _escape(filename) + "}"
    if name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
        commands = {
            "h1": "section",
            "h2": "subsection",
            "h3": "subsubsection",
            "h4": "paragraph",
            "h5": "subparagraph",
            "h6": "subparagraph",
        }
        content = "".join(_inline(child, assets) for child in node.children).strip()
        return rf"\{commands[name]}{{{content}}}"
    if name == "img":
        return _image(node, assets)
    if name == "blockquote":
        content = "\n".join(
            value for child in node.children if (value := _blocks(child, assets)).strip()
        )
        return "\\begin{quote}\n" + content + "\n\\end{quote}"
    if name == "hr":
        return r"\par\noindent\rule{\linewidth}{0.4pt}"
    if name in {"p", "div", "section", "article", "figure", "figcaption"}:
        if name == "figure":
            content = "\n".join(
                value for child in node.children if (value := _blocks(child, assets)).strip()
            )
            return "\\begin{figure}[htbp]\n\\centering\n" + content + "\n\\end{figure}"
        content = "".join(_inline(child, assets) for child in node.children).strip()
        if name == "figcaption" and content:
            return "\\caption{" + content + "}"
        return content
    return "\n".join(
        value for child in node.children if (value := _blocks(child, assets)).strip()
    )


def write_latex(book: Book, output: Path, *, assets_dir: Path | None = None) -> Path:
    """Write editable LaTeX source and copy referenced media/listings beside it."""
    output.parent.mkdir(parents=True, exist_ok=True)
    assets = AssetCollector(book, output, assets_dir)
    author = _escape(book.author)
    title = _escape(book.title)
    parts = [
        r"\documentclass[11pt,oneside]{book}",
        r"\usepackage[utf8]{inputenc}",
        r"\usepackage[T1]{fontenc}",
        r"\usepackage{graphicx}",
        r"\usepackage{hyperref}",
        r"\usepackage{tabularx}",
        r"\usepackage{listings}",
        r"\lstset{basicstyle=\ttfamily\small,breaklines=true,columns=fullflexible}",
        r"\setcounter{secnumdepth}{3}",
        r"\setcounter{tocdepth}{3}",
        "\\title{" + title + "}",
        "\\author{" + author + "}",
        r"\begin{document}",
        r"\maketitle",
        r"\tableofcontents",
    ]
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
        for child in body.children:
            rendered = _blocks(child, assets).strip()
            if rendered:
                parts.append(rendered)
    parts.append(r"\end{document}")
    output.write_text("\n\n".join(parts) + "\n", encoding="utf-8", newline="")
    return output


__all__ = ["write_latex"]
