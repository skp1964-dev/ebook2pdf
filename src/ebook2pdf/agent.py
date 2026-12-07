"""Optional agentic repair pass driven by the ebook2pdf skill.

The deterministic pipeline is complete on its own.  This module gives an
available model a narrow, auditable job: inspect a compact list of ambiguous
headings/code blocks and return JSON decisions.  The model never rewrites body
prose and cannot change the layout.
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass, field
from typing import Any, Protocol

from bs4 import BeautifulSoup, Tag

from .ingest.repair import looks_like_code, starts_code_block
from .ingest.text import canonical_lang
from .llm import LLMClient, LLMStatus, _suspicious
from .model import Book, Chapter
from .skill import SkillGuide, load_skill_guide
from .verify import VerifyResult


class ChatClient(Protocol):
    def status(self) -> LLMStatus: ...
    def chat(self, system: str, user: str, *, timeout: float | None = None) -> str: ...


@dataclass(slots=True)
class Candidate:
    id: int
    kind: str
    chapter: Chapter
    node: Any
    text: str
    current_language: str = ""


@dataclass(slots=True)
class LayoutReviewResult:
    actions: list[str] = field(default_factory=list)
    status: LLMStatus | None = None

    def summary(self) -> str:
        if self.actions:
            return "agent layout: " + ", ".join(self.actions)
        return "agent layout: no safe fix selected"


@dataclass(slots=True)
class AgentReviewResult:
    changes: list[str] = field(default_factory=list)
    skipped: int = 0
    candidates: int = 0
    skill_source: str = ""
    skill_fallback: bool = False
    status: LLMStatus | None = None

    def summary(self) -> str:
        return (
            f"agent: {self.candidates} candidates, {len(self.changes)} applied, "
            f"{self.skipped} skipped; skill={self.skill_source or 'fallback'}"
        )


SYSTEM_PREFIX = """You are the optional ebook2pdf structure-repair agent.
Use the following skill guide as your operating policy.  You are inspecting
only the ambiguous items supplied by the deterministic pipeline.  Do not
rewrite body prose.  Do not change page layout, styles or margins.

Return ONLY a JSON array of decisions.  Each object must have:
  id (int), action ("set_text" | "set_language" | "make_code" | "keep")
  text (for set_text), language (for set_language/make_code)
No markdown fences, no commentary.  If unsure, use "keep".
Operator feedback, when supplied, is authoritative for the listed ambiguous
items, but never overrides the rule against rewriting normal prose.

If operator feedback mentions figures, images, scaling, centering or page
margins, ignore it in this structural pass: a separate post-render layout
review handles those issues.

SKILL GUIDE
===========
"""

LAYOUT_SYSTEM_PREFIX = """You are the optional ebook2pdf layout-repair agent.
You receive a post-render margin verification report for a PDF.  Choose only
safe, predefined layout actions; you cannot rewrite prose, styles, page size or
margins.

Allowed actions:
  "fit_media"        - scale and center figures, images and SVG in the text box
  "align_equations"  - center equations and right-align their numbers
  "keep"             - leave the document unchanged

Return ONLY a JSON array of action strings, for example ["fit_media"].
No markdown fences and no commentary.  If unsure, return [].
"""


class AgentReviewer:
    def __init__(
        self,
        client: ChatClient | None = None,
        guide: SkillGuide | None = None,
    ) -> None:
        self.client = client or LLMClient()
        self.guide = guide or load_skill_guide()

    def review(
        self,
        book: Book,
        *,
        max_candidates: int = 80,
        extra_prompt: str = "",
    ) -> AgentReviewResult:
        status = self.client.status()
        result = AgentReviewResult(
            skill_source=str(self.guide.source) if self.guide.source else "",
            skill_fallback=self.guide.fallback,
            status=status,
        )
        if not status.reachable or not status.model:
            result.skipped = 0
            return result

        candidates, soups = self._collect(book, max_candidates)
        result.candidates = len(candidates)
        if not candidates:
            return result
        payload = [
            {
                "id": item.id,
                "kind": item.kind,
                "chapter": item.chapter.title,
                "text": item.text[:500],
                "current_language": item.current_language,
            }
            for item in candidates
        ]
        operator = extra_prompt.strip()
        user = ""
        if operator:
            user += (
                "Operator feedback/correction (authoritative for these ambiguous "
                "items):\n" + operator + "\n\n"
            )
        user += (
            "Book: " + book.title + "\nAmbiguous items:\n" + json.dumps(payload, ensure_ascii=False)
        )
        answer = self.client.chat(SYSTEM_PREFIX + self.guide.text, user)
        decisions = self._parse(answer)
        if decisions is None:
            result.skipped = len(candidates)
            return result

        by_id = {item.id: item for item in candidates}
        changed_chapters: set[int] = set()
        for decision in decisions:
            try:
                item = by_id[int(decision["id"])]
            except (KeyError, TypeError, ValueError):
                continue
            action = str(decision.get("action", "keep"))
            if action == "keep":
                continue
            if action == "set_text":
                if item.kind not in ("chapter_title", "heading"):
                    continue
                text = str(decision.get("text", "")).strip()
                if not text or text == item.text:
                    continue
                if item.kind == "chapter_title":
                    item.chapter.title = text
                    result.changes.append(f"{item.text} -> {text}")
                elif isinstance(item.node, Tag):
                    item.node.string = text
                    changed_chapters.add(id(item.chapter))
                    result.changes.append(f"{item.text} -> {text}")
                continue
            if action == "set_language":
                if item.kind != "code_language":
                    continue
                language = canonical_lang(str(decision.get("language", "")))
                if not language or language == "Code":
                    continue
                self._set_language(item.node, language)
                changed_chapters.add(id(item.chapter))
                result.changes.append(f"{item.text[:40]} -> {language}")
                continue
            if (
                action == "make_code"
                and item.kind == "paragraph_code"
                and isinstance(item.node, Tag)
            ):
                language = canonical_lang(str(decision.get("language", "Code")))
                if language == "Code":
                    continue
                replacement = self._make_code(item.node, item.text, language)
                item.node.replace_with(replacement)
                changed_chapters.add(id(item.chapter))
                result.changes.append(f"paragraph -> {language} code")

        for chapter in book.chapters:
            if id(chapter) in changed_chapters:
                soup = soups.get(id(chapter))
                if soup is not None:
                    body = soup.body
                    chapter.html = body.decode_contents() if body else soup.decode_contents()
        return result

    # ------------------------------------------------------------------
    def review_layout(
        self,
        verification: VerifyResult,
        *,
        extra_prompt: str = "",
    ) -> LayoutReviewResult:
        """Ask the model for a safe post-render layout action.

        This pass exists because verification runs after the structural
        review.  It is only invoked when media actually crosses the text box,
        so a clean conversion never pays for an extra model call.
        """
        status = self.client.status()
        result = LayoutReviewResult(status=status)
        if not (verification.media_out or verification.equation_issues):
            return result
        if not status.reachable or not status.model:
            return result

        samples = [
            {"page": page, "kind": kind, "bbox": list(bbox)}
            for page, kind, bbox in verification.media_out[:12]
        ]
        payload = {
            "pages_with_media_outside": verification.media_pages[:20],
            "images_outside": verification.images_outside,
            "drawings_outside": verification.drawings_outside,
            "equation_labels_checked": len(verification.equation_labels),
            "equation_issues": [
                {"page": page, "kind": kind, "value": value, "label": label}
                for page, kind, value, label in verification.equation_issues[:12]
            ],
            "samples": samples,
            "margins_cm": {
                "top": verification.margins.top_cm,
                "bottom": verification.margins.bottom_cm,
                "left": verification.margins.left_cm,
                "right": verification.margins.right_cm,
            },
        }
        operator = extra_prompt.strip()
        user = ""
        if operator:
            user += "Operator feedback:\n" + operator + "\n\n"
        user += "Post-render verification:\n" + json.dumps(payload, ensure_ascii=False)
        answer = self.client.chat(LAYOUT_SYSTEM_PREFIX, user)
        actions = self._parse_actions(answer)
        result.actions = [
            action for action in ("fit_media", "align_equations") if action in actions
        ]
        return result

    # ------------------------------------------------------------------
    def _collect(
        self, book: Book, max_candidates: int
    ) -> tuple[list[Candidate], dict[int, BeautifulSoup]]:
        candidates: list[Candidate] = []
        soups: dict[int, BeautifulSoup] = {}

        def add(kind: str, chapter: Chapter, node: Any, text: str, language: str = "") -> None:
            if len(candidates) >= max_candidates:
                return
            candidates.append(
                Candidate(
                    id=len(candidates),
                    kind=kind,
                    chapter=chapter,
                    node=node,
                    text=text,
                    current_language=language,
                )
            )

        for chapter in book.chapters:
            soup = BeautifulSoup(chapter.html, "lxml")
            soups[id(chapter)] = soup
            if _suspicious(chapter.title):
                add("chapter_title", chapter, None, chapter.title)
            for heading in soup.find_all(["h1", "h2", "h3"]):
                text = heading.get_text(" ", strip=True)
                if text and _suspicious(text):
                    add("heading", chapter, heading, text)
            for block in soup.find_all("div", class_="code-block"):
                pre = block.find("pre")
                if pre is None:
                    continue
                language = block.get("data-lang") or ""
                if not language:
                    span = block.find("span", class_="code-lang")
                    language = span.get_text(" ", strip=True) if span else ""
                if canonical_lang(language) in ("", "Code", "Text"):
                    add("code_language", chapter, block, pre.get_text()[:500], language)
            for pre in soup.find_all("pre"):
                if pre.find_parent("div", class_="code-block"):
                    continue
                code = pre.find("code")
                classes = (code.get("class", []) if code else []) + pre.get("class", [])
                language = next(
                    (c.removeprefix("language-") for c in classes if c.startswith("language-")),
                    "",
                )
                if canonical_lang(language) in ("", "Code", "Text"):
                    add("code_language", chapter, pre, pre.get_text()[:500], language)
            for paragraph in soup.find_all("p"):
                if paragraph.find_parent(["pre", "div"], class_="code-block"):
                    continue
                if paragraph.find_parent(["li", "td", "th"]):
                    continue
                text = paragraph.get_text(" ", strip=True)
                if (
                    text
                    and len(text) < 300
                    and starts_code_block(text)
                    and looks_like_code(text)
                    and not text.endswith(".")
                ):
                    add("paragraph_code", chapter, paragraph, text)
        return candidates, soups

    @staticmethod
    def _parse_actions(answer: str) -> list[str]:
        match = re.search(r"\[.*\]", answer, re.S)
        if not match:
            return []
        try:
            value = json.loads(match.group(0))
        except json.JSONDecodeError:
            return []
        if not isinstance(value, list):
            return []
        return [str(item) for item in value]

    @staticmethod
    def _parse(answer: str) -> list[dict[str, Any]] | None:
        match = re.search(r"\[.*\]", answer, re.S)
        if not match:
            return None
        try:
            value = json.loads(match.group(0))
        except json.JSONDecodeError:
            return None
        return value if isinstance(value, list) else None

    @staticmethod
    def _set_language(node: Tag, language: str) -> None:
        block = node
        if node.name == "div":
            block["data-lang"] = language
            span = node.find("span", class_="code-lang")
            if span is None:
                head = node.find("div", class_="code-head")
                if head is None:
                    head = BeautifulSoup("<div class='code-head'></div>", "lxml").div
                    node.insert(0, head)
                span = BeautifulSoup(
                    f"<span class='code-lang'>{html.escape(language)}</span>", "lxml"
                ).span
                head.insert(0, span)
            else:
                span.string = language
        else:
            block["data-lang"] = language
            code = node.find("code")
            if code is not None:
                code["class"] = [f"language-{language.lower()}"]

    @staticmethod
    def _make_code(node: Tag, text: str, language: str) -> Tag:
        soup = BeautifulSoup("", "lxml")
        wrapper = soup.new_tag("div")
        wrapper["class"] = ["code-block"]
        wrapper["data-lang"] = language
        head = soup.new_tag("div")
        head["class"] = ["code-head"]
        span = soup.new_tag("span")
        span["class"] = ["code-lang"]
        span.string = language
        head.append(span)
        pre = soup.new_tag("pre")
        code = soup.new_tag("code")
        code.string = text
        pre.append(code)
        wrapper.append(head)
        wrapper.append(pre)
        return wrapper
