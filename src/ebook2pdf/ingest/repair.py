"""Repair pass for EPUBs produced by a PDF text extractor.

Such EPUBs have no real ``<pre>``: every visual code line is a paragraph and
indentation lives in CSS classes.  This module reconstructs chapters, code
blocks, bullets, notes and headings using the heuristics documented in the
``ebook-to-pdf`` skill.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field

from bs4 import BeautifulSoup, Tag

from ..model import Chapter
from .text import (
    canonical_lang,
    clean_heading,
    clean_prose,
    detect_lang,
    looks_like_prose,
    norm_space,
    split_merged_code,
)

INDENT = {
    "class_s9U": 0,
    "class_s9X": 0,
    "class_s9Z-0": 1,
    "class_sAB": 1,
    "class_s4UV": 1,
    "class_s4V9": 1,
    "class_s4VG": 1,
    "class_s1ZD": 1,
    "class_sV7": 1,
    "class_sVA": 1,
    "class_s5ER": 1,
    "class_sKY": 1,
    "class_sM1": 2,
    "class_s4VC": 2,
    "class_sAR": 2,
    "class_s4VR": 2,
    "class_s202": 2,
    "class_s2CV": 2,
    "class_s3E8": 2,
    "class_s3J5": 2,
    "class_s3J7": 2,
    "class_s16D": 2,
    "class_s17A": 2,
    "class_s5UG": 2,
    "class_s5UJ": 2,
    "class_s60Y": 3,
    "class_sVM": 3,
    "class_sVG": 3,
    "class_s3GW": 3,
    "class_s5UD": 3,
    "class_s17C": 3,
}

STRONG_CODE = {
    "class_s9U",
    "class_s9X",
    "class_s9Z-0",
    "class_sAB",
    "class_sM1",
    "class_sAR",
    "class_s1ZD",
    "class_s4UV",
    "class_s4V9",
    "class_s4VC",
    "class_s4VG",
    "class_s4VR",
    "class_s5ER",
    "class_s5UD",
    "class_s5UG",
    "class_s5UJ",
    "class_s16D",
    "class_s17A",
    "class_s17C",
    "class_s2CV",
    "class_s3E8",
    "class_s3J5",
    "class_s3J7",
    "class_s3GW",
    "class_s202",
    "class_s60Y",
    "class_sVA",
    "class_sVG",
    "class_sVM",
    "class_sV7",
    "class_sKY",
}

HEADING_CLASSES = {
    "class_s5K-0",
    "class_s5K-1",
    "class_s9S",
    "class_s15K",
    "class_sTF",
    "class_s4E",
    "class_s4J-1",
}

PROSE_CLASSES = {
    "class_s4J-0",
    "class_s4W-0",
    "class_s4U-0",
    "class_s4W-1",
    "class_s4U-1",
    "class_s5H-0",
    "class_s5H-1",
    "class_s5H-2",
    "class_s4TV-0",
    "class_s4TV-1",
    "class_s4G",
    "class_s5K-0",
    "class_s5K-1",
    "class_s9S",
    "class_s15K",
    "class_sTF",
    "class_sTD",
    "class_sER",
    "class_s56",
    "class_s6RX",
    "class_sPU",
    "class_s75X",
    "class_s9B",
    "class_s2G3",
    "class_sE8",
    "class_sEV",
    "class_sET",
    "class_sHB",
    "class_s3MS",
    "class_s4E",
    "class_s4J-1",
    "class_s5K-2",
    "class_s4SG",
}

DOCKER_COMMANDS = re.compile(
    r"^(FROM|WORKDIR|COPY|ADD|RUN|CMD|ENTRYPOINT|EXPOSE|ENV|ARG|VOLUME|"
    r"USER|LABEL|HEALTHCHECK|SHELL|ONBUILD|STOPSIGNAL|MAINTAINER)\b"
)
CODE_START_RE = re.compile(
    r"^(?:import|from|def|class|async|await|return|const|let|var|function|"
    r"export|default|if|elif|else|for|while|try|except|catch|finally|raise|"
    r"with|switch|case|break|continue|pass|print|app\.|router\.|db\.|client\.|"
    r"collection\.|console\.|pip|npm|npx|cd|mkdir|sudo|git|docker|curl|wget|"
    r"uvicorn|python|source|apt|chmod|pylint|mypy|yarn|pnpm|node|mongod|"
    r"redis-server|systemctl|service|module\.exports|exports\.|require\(|"
    r"useEffect|useState)\b"
)
CODE_PUNCT_RE = re.compile(r"[{};=<>]|\(\)|\([^)]*\)|\[[^\]]*\]")


def _cls(el: Tag) -> str:
    values = el.get("class") or [""]
    return values[0] if values else ""


def _indent_level(cls: str) -> int:
    return INDENT.get(cls, 0)


def looks_like_code(text: str) -> bool:
    t = norm_space(text)
    if not t:
        return False
    if t[0] in "#/@<{[}]":
        return True
    if DOCKER_COMMANDS.match(t):
        return True
    if CODE_START_RE.match(t):
        return True
    if re.match(r"^[A-Za-z_][\w.]*\s*[:=]", t):
        return True
    if t.endswith(("(", "{", ";", ",", ":")) and len(t) < 90:
        return True
    if re.fullmatch(r"[a-z_][\w.]*[,:]?", t):
        return True
    words = t.split()
    if len(words) >= 8 and t.endswith(".") and not re.search(r"[{};=<>]", t):
        return False
    if len(words) >= 12 and t.endswith(".") and not re.search(r"[{};=<>]", t):
        return False
    return bool(CODE_PUNCT_RE.search(t))


def starts_code_block(text: str) -> bool:
    t = norm_space(text)
    if not t:
        return False
    if t[0] in "#/@<{[}]":
        return True
    if t in ("}", "});", "};", ")", ");", "]", "],", "},", "};"):
        return True
    if DOCKER_COMMANDS.match(t):
        return True
    return bool(CODE_START_RE.match(t))


def is_heading_p(el: Tag) -> bool:
    if el.name != "p":
        return False
    c = _cls(el)
    t = norm_space(el.get_text(" ", strip=True))
    if not t or t.startswith(("●", "•")):
        return False
    if t in {
        "Python",
        "Bash",
        "JavaScript",
        "JSON",
        "HTML",
        "CSS",
        "SQL",
        "TypeScript",
        "YAML",
        "Dockerfile",
        "Shell",
        "JSX",
        "React",
        "MongoDB",
        "Node.js",
        "TOML",
        "INI",
        "Ini, TOML",
        "Nginx",
        "Tree",
    }:
        return False
    if re.match(r"^[a-z_][\w.]*\s*[:=]", t):
        return False
    if re.match(r"^(try|else|elif|catch|finally|do|case|default|break|continue|pass)\b", t):
        return False
    if DOCKER_COMMANDS.match(t):
        return False
    if CODE_START_RE.match(t) or starts_code_block(t):
        return False
    if c in {"class_s5K-0", "class_s5K-1", "class_s9S", "class_s15K", "class_sTF", "class_s4J-1"}:
        return len(t) <= 150
    if c == "class_s4E":
        return len(t) <= 110 and not t.endswith(".")
    if c == "class_s4G":
        return len(t) <= 70 and not t.endswith(".")
    if c in {"class_s9X", "class_s4J-0", "class_s4E", "class_s5H-2"}:
        looks_like_title = t[:1].isupper() or bool(re.match(r"^\d+\.\s", t))
        return (
            looks_like_title
            and len(t) <= 80
            and len(t.split()) <= 10
            and not t.endswith(".")
            and not re.search(r"[=;{}\[\]]", t)
        )
    return False


@dataclass
class Repairer:
    """Reconstruct chapters from one or more PDF-derived spine documents."""

    chapters: list[Chapter] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    _label: str = ""
    _title: str = ""

    def parse(self, docs: list[tuple[str, BeautifulSoup]]) -> list[Chapter]:
        for name, soup in docs:
            self._parse_doc(name, soup)
        if not self.chapters:
            self.warnings.append("PDF-derived EPUB: no chapters could be reconstructed")
        return self.chapters

    def _parse_doc(self, name: str, soup: BeautifulSoup) -> None:
        body = soup.body or soup
        els = [e for e in body.find_all(recursive=False) if isinstance(e, Tag)]
        starts = [i for i, e in enumerate(els) if e.name == "h1"]
        if not starts:
            starts = [i for i, e in enumerate(els) if e.name == "h2"][:1]
        if not starts:
            return
        for si, start in enumerate(starts):
            end = starts[si + 1] if si + 1 < len(starts) else len(els)
            seg = els[start:end]
            label, title, consumed = self._chapter_head(seg)
            if not title:
                continue
            self._label, self._title = label, title
            blocks: list[str] = []
            self._parse_blocks(seg[consumed:], blocks)
            self.chapters.append(
                Chapter(
                    title=title,
                    label=label,
                    html="\n".join(blocks),
                    source=name,
                )
            )

    def _chapter_head(self, seg: list[Tag]) -> tuple[str, str, int]:
        first = seg[0]
        text = clean_heading(first.get_text(" ", strip=True))
        if first.name == "h1" and re.match(r"^Chapter\s+(\d+)$", text, re.I):
            label = text.title()
            if len(seg) > 1 and seg[1].name == "h2":
                return label, clean_heading(seg[1].get_text(" ", strip=True)), 2
            return label, text, 1
        if first.name == "h1":
            m = re.match(r"^Appendix\s+([A-Z])\s*:\s*(.+)$", text, re.I)
            if m:
                return f"Appendix {m.group(1).upper()}", clean_heading(m.group(2)), 1
            return "", text, 1
        if first.name == "h2" and re.match(r"^Appendix\s+[A-Z]$", text, re.I):
            label = text.title()
            if len(seg) > 1 and seg[1].name == "h3":
                return label, clean_heading(seg[1].get_text(" ", strip=True)), 2
            return label, text, 1
        return "", text, 1

    def _parse_blocks(self, els: list[Tag], out: list[str]) -> None:
        i = 0
        while i < len(els):
            el = els[i]
            name = el.name or ""
            c = _cls(el)
            text = norm_space(el.get_text(" ", strip=True))

            if name in ("script", "style", "svg", "img", "hr"):
                i += 1
                continue
            if re.fullmatch(r"`{2,}\w*", text):
                i += 1
                continue

            if name == "p" and text in {
                "Python",
                "Bash",
                "JavaScript",
                "JSON",
                "HTML",
                "CSS",
                "SQL",
                "TypeScript",
                "YAML",
                "Dockerfile",
                "Shell",
                "JSX",
                "React",
                "MongoDB",
                "Node.js",
                "TOML",
                "INI",
                "Ini, TOML",
                "Nginx",
                "Tree",
            }:
                lines, i = self._collect_code(els, i + 1, lang=text)
                if lines:
                    out.append(self._code_html(text, lines))
                continue

            if (
                name == "p"
                and c in STRONG_CODE
                and not is_heading_p(el)
                and not looks_like_prose(text)
            ):
                lines, i = self._collect_code(els, i, text, c)
                if lines:
                    out.append(self._code_html(detect_lang("\n".join(lines)), lines))
                continue

            if (
                name == "p"
                and starts_code_block(text)
                and not is_heading_p(el)
                and not looks_like_prose(text)
            ):
                lines, i = self._collect_code(els, i, text, c)
                if lines:
                    out.append(self._code_html(detect_lang("\n".join(lines)), lines))
                continue

            if name in ("h2", "h3", "h4", "h5", "h6"):
                level = {"h2": 2, "h3": 2, "h4": 3, "h5": 2, "h6": 2}[name]
                out.append(self._heading_html(clean_heading(text), level))
                i += 1
                continue

            if is_heading_p(el):
                level = 2 if c in {"class_s15K", "class_sTF"} else 3
                out.append(self._heading_html(clean_heading(text), level))
                i += 1
                continue

            if name == "p" and text.startswith(("●", "•")):
                items, i = self._collect_bullets(els, i)
                if items:
                    out.append(self._ul_html(items))
                continue

            if name == "p" and (
                c in {"class_s75X", "class_s9B", "class_s5H-2"}
                or re.match(r"^(Note|Remember|Important|Warning|Tip)\s*:", text)
            ):
                out.append(
                    '<aside class="note"><p>' + html.escape(clean_prose(text)) + "</p></aside>"
                )
                i += 1
                continue

            if name == "table":
                out.append(self._table_html(el))
                i += 1
                continue

            if name == "img":
                src = el.get("src", "")
                if src:
                    out.append(
                        '<figure class="figure"><img src="'
                        + html.escape(src)
                        + '" alt=""/></figure>'
                    )
                i += 1
                continue

            if name == "p":
                t = clean_prose(text)
                if t:
                    out.append(
                        ('<p class="lead">' if c in {"class_s56", "class_s6RX"} else "<p>")
                        + html.escape(t)
                        + "</p>"
                    )
                i += 1
                continue

            if name in ("div", "section", "article"):
                self._parse_blocks(
                    [e for e in el.find_all(recursive=False) if isinstance(e, Tag)], out
                )
            i += 1

    def _heading_html(self, text: str, level: int) -> str:
        tag = "h2" if level == 2 else "h3"
        return f"<{tag}>{html.escape(text)}</{tag}>"

    def _is_code_el(self, el: Tag, lang: str = "") -> bool:
        if el.name != "p":
            return False
        t = norm_space(el.get_text(" ", strip=True))
        if not t or t in {
            "Python",
            "Bash",
            "JavaScript",
            "JSON",
            "HTML",
            "CSS",
            "SQL",
            "TypeScript",
            "YAML",
            "Dockerfile",
            "Shell",
            "JSX",
            "React",
            "MongoDB",
            "Node.js",
            "TOML",
            "INI",
            "Ini, TOML",
            "Nginx",
            "Tree",
        }:
            return False
        if is_heading_p(el) or looks_like_prose(t):
            return False
        c = _cls(el)
        if c in STRONG_CODE:
            return True
        if c in PROSE_CLASSES:
            if c not in {"class_s4J-0", "class_sER"}:
                return False
            if looks_like_code(t):
                return True
            return bool(
                lang in ("Bash", "Shell", "Dockerfile")
                and len(t) < 120
                and not t.endswith(".")
                and not t.startswith(("●", "•"))
                and t.split()[0].islower()
            )
        return looks_like_code(t) and len(t) < 160

    def _collect_code(
        self,
        els: list[Tag],
        i: int,
        first_text: str | None = None,
        first_cls: str | None = None,
        lang: str = "",
    ) -> tuple[list[str], int]:
        lines: list[tuple[int, str]] = []

        def push(cls: str, piece: str) -> None:
            raw = piece.replace("\xa0", " ")
            lead = len(raw) - len(raw.lstrip(" "))
            body = re.sub(r"[ \t]+", " ", raw).strip()
            if body and not re.fullmatch(r"`{2,}\w*", body):
                lines.append((_indent_level(cls) + lead // 4, body))

        if first_text is not None:
            for piece in split_merged_code(first_text):
                push(first_cls or "", piece)
            i += 1
        while i < len(els) and self._is_code_el(els[i], lang):
            el = els[i]
            for piece in split_merged_code(el.get_text(" ", strip=True)):
                push(_cls(el), piece)
            i += 1
        if not lines:
            return [], i
        floor = min(level for level, _ in lines)
        return [" " * (4 * max(0, level - floor)) + text for level, text in lines], i

    def _code_html(self, lang: str, lines: list[str]) -> str:
        lang = {"Ini, TOML": "TOML", "INI": "INI"}.get(lang, lang)
        lang = lang if lang and lang != "Code" else detect_lang("\n".join(lines))
        lang = canonical_lang(lang)
        return (
            f'<div class="code-block" data-lang="{html.escape(lang)}">'
            '<div class="code-head"><span class="code-lang">'
            + html.escape(lang)
            + "</span></div><pre><code>"
            + html.escape("\n".join(lines))
            + "</code></pre></div>"
        )

    def _collect_bullets(self, els: list[Tag], i: int) -> tuple[list[str], int]:
        items: list[str] = []
        while i < len(els) and els[i].name == "p":
            t = norm_space(els[i].get_text(" ", strip=True))
            if not t.startswith(("●", "•")):
                break
            body = norm_space(re.sub(r"^[●•]\s*", "", t))
            if not body:
                if i + 1 < len(els) and els[i + 1].name == "p":
                    body = norm_space(els[i + 1].get_text(" ", strip=True))
                    i += 1
                else:
                    i += 1
                    continue
            body = clean_prose(body)
            if body:
                items.append(body)
            i += 1
        return items, i

    def _ul_html(self, items: list[str]) -> str:
        lis = []
        for item in items:
            m = re.match(r"^([^:]{2,70}):\s+(.+)$", item)
            if m and not re.search(r"[{};=<>]", m.group(1)):
                lis.append(
                    "<li><strong>"
                    + html.escape(m.group(1))
                    + ":</strong> "
                    + html.escape(m.group(2))
                    + "</li>"
                )
            else:
                lis.append("<li>" + html.escape(item) + "</li>")
        return '<ul class="bullet-list">' + "".join(lis) + "</ul>"

    def _table_html(self, table: Tag) -> str:
        rows: list[list[str]] = []
        header: list[str] | None = None
        for tr in table.find_all("tr"):
            cells = []
            for cell in tr.find_all(["td", "th"]):
                for p in cell.find_all("p"):
                    p.unwrap()
                cells.append(html.escape(norm_space(cell.get_text(" ", strip=True))))
            if header is None and cells:
                header = cells
            else:
                rows.append(cells)
        if not header:
            return ""
        head = "".join(f"<th>{c}</th>" for c in header)
        body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows)
        caption = self._title or "Data"
        return (
            '<figure class="table-figure">'
            f"<figcaption>Table: {html.escape(caption)}</figcaption>"
            f'<table class="data-table"><thead><tr>{head}</tr></thead>'
            f"<tbody>{body}</tbody></table></figure>"
        )
