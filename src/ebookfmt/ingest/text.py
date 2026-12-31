"""Small deterministic text repairs shared by importers."""

from __future__ import annotations

import html
import re

LANGS = {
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
}

CODE_EXT = {
    "Python": "py",
    "Bash": "sh",
    "Shell": "sh",
    "JavaScript": "js",
    "TypeScript": "ts",
    "JSX": "jsx",
    "React": "jsx",
    "JSON": "json",
    "HTML": "html",
    "CSS": "css",
    "SQL": "sql",
    "YAML": "yaml",
    "TOML": "toml",
    "INI": "ini",
    "Dockerfile": "dockerfile",
    "Nginx": "conf",
    "Tree": "txt",
}


def norm_space(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


def clean_prose(text: str) -> str:
    """Repair the most common PDF/EPUB extraction artefacts in prose."""
    t = text.replace("\xa0", " ")
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    t = re.sub(r"([,;])([A-Za-z])", r"\1 \2", t)
    t = re.sub(r"([a-z])\.([A-Z])", r"\1. \2", t)
    t = re.sub(r"\bvs\.\.(?=[A-Z])", "vs. .", t)
    t = re.sub(r"^`{2,}(?:python|bash|javascript|json|html|css)?\s*", "", t, flags=re.I)
    t = re.sub(r"\s{2,}", " ", t)
    return t.strip()


def clean_heading(text: str) -> str:
    t = norm_space(text)
    t = re.sub(r"^INTRODUCTIO\s+N$", "Introduction", t, flags=re.I)
    t = re.sub(r"^Conclusio\s+n$", "Conclusion", t, flags=re.I)
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    t = re.sub(r"\bvs\.\.(?=[A-Z])", "vs. .", t)
    return t.strip()


LANG_ALIASES = {
    "python": "Python",
    "py": "Python",
    "bash": "Bash",
    "sh": "Bash",
    "shell": "Bash",
    "zsh": "Bash",
    "javascript": "JavaScript",
    "js": "JavaScript",
    "node": "JavaScript",
    "typescript": "TypeScript",
    "ts": "TypeScript",
    "jsx": "JSX",
    "tsx": "TypeScript",
    "react": "JSX",
    "json": "JSON",
    "html": "HTML",
    "xml": "HTML",
    "css": "CSS",
    "sql": "SQL",
    "yaml": "YAML",
    "yml": "YAML",
    "toml": "TOML",
    "ini": "INI",
    "dockerfile": "Dockerfile",
    "docker": "Dockerfile",
    "nginx": "Nginx",
    "tree": "Tree",
    "text": "Text",
    "plain": "Text",
}


def canonical_lang(lang: str) -> str:
    value = (lang or "").strip()
    return LANG_ALIASES.get(value.lower(), value or "Code")


def code_extension(lang: str) -> str:
    return CODE_EXT.get(canonical_lang(lang), "txt")


def detect_lang(text: str) -> str:
    t = text.strip()
    if re.match(r"^\s*[\[{]", t) and ('"' in t) and (":" in t):
        return "JSON"
    if re.match(r"^\s*<[a-zA-Z!/]", t) and re.search(r"</|/>", t):
        return "HTML"
    if re.search(
        r"^\s*(?:from\s+\w+\s+import|import\s+\w+|def\s+\w+|class\s+\w+.*:|"
        r"async\s+def|if\s+__name__)",
        t,
        re.M,
    ):
        return "Python"
    if re.search(
        r"\b(?:const|let|var|function|=>|document\.|useState|useEffect|"
        r"module\.exports|require\()",
        t,
    ) or re.search(r"</?[a-z][\w-]*", t):
        return "JavaScript"
    if re.search(r"^\s*\[\[?[\w.-]+\]\]?\s*$", t, re.M):
        return "TOML"
    if re.search(r"^\s*(?:FROM|WORKDIR|COPY|RUN|CMD|EXPOSE)\s", t, re.M):
        return "Dockerfile"
    if re.search(r"^\s*(?:---|on|jobs|steps|services|version|name):", t, re.M):
        return "YAML"
    if re.search(
        r"^\s*(?:SELECT\s|INSERT\s+INTO\s|UPDATE\s+\w+\s+SET\s|DELETE\s+FROM\s|"
        r"CREATE\s+TABLE\s|ALTER\s+TABLE\s|DROP\s+TABLE\s)",
        t,
        re.I | re.M,
    ):
        return "SQL"
    if re.search(
        r"^\s*(?:sudo|apt|apt-get|pip|npm|npx|yarn|pnpm|cd|mkdir|git|docker|"
        r"curl|wget|uvicorn|python|source|export|chmod|pylint|mypy|systemctl|"
        r"service|mongod|redis-server)\b",
        t,
        re.M,
    ):
        return "Bash"
    if re.search(r"^[├└]──", t, re.M):
        return "Tree"
    lines = [ln.strip() for ln in t.splitlines() if ln.strip()]
    if (
        lines
        and all(re.fullmatch(r"[\w./-]+/?", ln) for ln in lines)
        and any(ln.endswith("/") for ln in lines)
    ):
        return "Tree"
    return "Code"


def looks_like_prose(text: str) -> bool:
    """A complete sentence dressed in a code class by a PDF converter."""
    t = norm_space(text)
    if not t or not t[:1].isupper():
        return False
    if len(t.split()) < 8 or not t.endswith((".", "!", "?")):
        return False
    return not re.search(r"[{};=<>]", t)


def split_merged_code(text: str) -> list[str]:
    """Repair the handful of paragraphs where a PDF converter merged lines."""
    t = norm_space(text)
    out = [t]
    if len(re.findall(r"\bfrom\s+\w+\s+import\b", t)) > 1:
        out = re.split(r"\s+(?=from\s+\w+\s+import\b)", t)
    elif re.match(r"^class\s+\w+\([^)]*\):\s+", t) and len(re.findall(r"\w+:\s", t)) > 2:
        head, rest = re.split(r":\s+", t, maxsplit=1)
        fields = re.split(r"\s+(?=\w+:\s)", rest)
        out = [head + ":"] + ["    " + f.strip() for f in fields if f.strip()]
    return out


def heading_label(title: str) -> tuple[str, str]:
    """Split a leading ``Chapter 3`` / ``Appendix A`` label from a title."""
    t = clean_heading(title)
    m = re.match(r"^Chapter\s+(\d+)\s*[:\-—.]?\s*(.+)$", t, re.I)
    if m:
        return f"Chapter {m.group(1)}", m.group(2).strip()
    m = re.match(r"^Appendix\s+([A-Z])\s*[:\-—.]?\s*(.+)$", t, re.I)
    if m:
        return f"Appendix {m.group(1).upper()}", m.group(2).strip()
    return "", t


def escape(text: str) -> str:
    return html.escape(text)
