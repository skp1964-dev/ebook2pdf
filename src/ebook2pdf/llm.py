"""Optional OpenAI-compatible and local Ollama helpers.

The deterministic pipeline never needs a model.  ``--llm`` enables a
conservative heading/title cleanup pass when a model is reachable.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

import httpx
from bs4 import BeautifulSoup

from .config import LLMSettings
from .errors import Ebook2PDFError
from .model import Book


@dataclass(slots=True)
class LLMStatus:
    provider: str
    model: str
    url: str
    reachable: bool
    detail: str = ""


class LLMClient:
    def __init__(self, settings: LLMSettings | None = None) -> None:
        self.settings = settings or LLMSettings.from_env()
        self.provider = ""
        self.model = ""
        self.url = ""

    def status(self) -> LLMStatus:
        settings = self.settings
        if settings.api_configured:
            base = settings.api_url.rstrip("/")
            if not base.endswith("/chat/completions"):
                base = (
                    base + "/chat/completions"
                    if base.endswith("/v1")
                    else base + "/v1/chat/completions"
                )
            try:
                # Do not send a paid completion just to probe. The models endpoint
                # is a cheap reachability check when available.
                root = settings.api_url.rstrip("/")
                if root.endswith("/chat/completions"):
                    root = root.rsplit("/chat/completions", 1)[0]
                response = httpx.get(
                    root + "/models",
                    headers={"Authorization": f"Bearer {settings.api_key}"},
                    timeout=5,
                )
                reachable = response.status_code < 500
                detail = (
                    "OpenAI-compatible endpoint"
                    if response.status_code < 400
                    else f"HTTP {response.status_code}"
                )
                return LLMStatus("openai", settings.model, settings.api_url, reachable, detail)
            except Exception as exc:
                return LLMStatus("openai", settings.model, settings.api_url, False, str(exc))
        try:
            response = httpx.get(settings.ollama_url + "/api/tags", timeout=2)
            response.raise_for_status()
            names = [m.get("name", "") for m in response.json().get("models", []) if m.get("name")]
            embedding_markers = ("embed", "bge", "e5-", "minilm", "nomic-embed")
            chat_models = [
                name
                for name in names
                if not any(marker in name.lower() for marker in embedding_markers)
            ]
            model = settings.model or (chat_models[0] if chat_models else "")
            detail = (
                "chat models: " + ", ".join(chat_models[:8])
                if chat_models
                else "no local chat model (only embeddings found)"
            )
            return LLMStatus("ollama", model, settings.ollama_url, bool(model), detail)
        except Exception as exc:
            return LLMStatus("none", "", "", False, str(exc))

    def _endpoint(self) -> tuple[str, dict[str, str], str, str]:
        if self.settings.api_configured:
            base = self.settings.api_url.rstrip("/")
            if base.endswith("/chat/completions"):
                url = base
            elif base.endswith("/v1"):
                url = base + "/chat/completions"
            else:
                url = base + "/v1/chat/completions"
            headers = {
                "Authorization": f"Bearer {self.settings.api_key}",
                "Content-Type": "application/json",
            }
            return url, headers, "openai", self.settings.model
        status = self.status()
        if status.provider != "ollama" or not status.model:
            raise Ebook2PDFError(
                "No LLM configured. Set EBOOK2PDF_API_KEY/EBOOK2PDF_API_URL/"
                "EBOOK2PDF_API_MODEL or start a local Ollama with a model."
            )
        return (
            self.settings.ollama_url + "/api/chat",
            {"Content-Type": "application/json"},
            "ollama",
            status.model,
        )

    def chat(self, system: str, user: str, *, timeout: float | None = None) -> str:
        url, headers, provider, model = self._endpoint()
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0,
            "stream": False,
        }
        response = httpx.post(
            url,
            headers=headers,
            json=payload,
            timeout=timeout or self.settings.timeout,
        )
        response.raise_for_status()
        data = response.json()
        if provider == "ollama":
            return data.get("message", {}).get("content", "")
        return data["choices"][0]["message"]["content"]


def _suspicious(text: str) -> bool:
    return bool(re.search(r"\s{2,}|\b[A-Z]{4,}\s+[A-Z]\b|[a-z][A-Z][a-z]", text) or text.isupper())


def normalize_book_titles(book: Book, client: LLMClient | None = None) -> list[str]:
    """Ask the model to repair suspicious chapter titles/headings.

    Returns the new titles that were changed.  A malformed answer leaves the
    book untouched, so deterministic output is never lost.
    """
    client = client or LLMClient()
    candidates: list[tuple[str, str, Any]] = []
    chapter_soups: dict[int, tuple[Any, BeautifulSoup]] = {}
    for chapter in book.chapters:
        if _suspicious(chapter.title):
            candidates.append(("chapter", chapter.title, chapter))
        soup = BeautifulSoup(chapter.html, "lxml")
        chapter_soups[id(chapter)] = (chapter, soup)
        for heading in soup.find_all(["h2", "h3", "h1"]):
            text = heading.get_text(" ", strip=True)
            if _suspicious(text):
                candidates.append(("heading", text, heading))
    if not candidates:
        return []
    payload = [{"id": i, "text": text} for i, (_kind, text, _obj) in enumerate(candidates)]
    answer = client.chat(
        "You repair OCR/PDF extraction artefacts in book headings. "
        "Return only a JSON array of objects with id and corrected text. "
        "Do not rewrite normal prose; only fix spacing, split words and casing.",
        json.dumps(payload, ensure_ascii=False),
    )
    match = re.search(r"\[.*\]", answer, re.S)
    if not match:
        return []
    try:
        corrections = json.loads(match.group(0))
    except json.JSONDecodeError:
        return []
    changed: list[str] = []
    for item in corrections:
        try:
            index = int(item["id"])
            new_text = str(item["text"]).strip()
        except (KeyError, TypeError, ValueError):
            continue
        if not (0 <= index < len(candidates)) or not new_text:
            continue
        kind, old_text, obj = candidates[index]
        if new_text == old_text:
            continue
        if kind == "chapter":
            obj.title = new_text
        else:
            obj.string = new_text
        changed.append(f"{old_text} -> {new_text}")
    for chapter, soup in chapter_soups.values():
        if any(
            kind == "heading" and id(obj) in {id(h) for h in soup.find_all(["h2", "h3", "h1"])}
            for kind, _old, obj in candidates
        ):
            body = soup.body
            chapter.html = body.decode_contents() if body else soup.decode_contents()
    return changed
