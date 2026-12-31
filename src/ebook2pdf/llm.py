"""Optional LLM helpers: local server probing plus environment overrides.

The deterministic pipeline never needs a model.  ``--llm`` (and ``--agent``)
enable a conservative heading/title cleanup pass when a model is reachable.

No configuration is required: ebook2pdf probes local OpenAI- or
Anthropic-compatible servers on their default ports — Basalt (:18080,
highest priority), Strata (:8090) and Ollama (:11434, movable with
``EBOOK2PDF_OLLAMA_URL``) — and uses the model they serve.  The
``EBOOK2PDF_API_*`` variables are optional overrides: ``EBOOK2PDF_API_URL``
replaces the probe list, ``EBOOK2PDF_API_MODEL`` pins the model instead of
auto-detection and ``EBOOK2PDF_API_KEY`` adds a Bearer token for remote
endpoints.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

import httpx
from bs4 import BeautifulSoup

from .config import DEFAULT_SERVERS, LLMServer, LLMSettings, load_llm_settings
from .errors import Ebook2PDFError
from .model import Book

# Local servers probed in priority order when no endpoint override is set.
# Basalt is the highest-priority candidate; Strata answers the same
# OpenAI-compatible API on port 8090.
LOCAL_LLM_SERVERS: tuple[tuple[str, str], ...] = (
    ("basalt", "http://127.0.0.1:18080/v1"),
    ("strata", "http://127.0.0.1:8090/v1"),
)
PROBE_TIMEOUT = 3.0

# Model names containing these markers are embedding models, never chat models.
EMBEDDING_MARKERS = ("embed", "bge", "e5-", "minilm", "nomic-embed")

# Prompt/response budget: local models may serve small context windows
# (<128K), so every payload we build is capped well below that.
MAX_TITLE_CANDIDATES = 40  # headings sent in one repair pass
MAX_TITLE_TEXT_LEN = 200  # characters kept per candidate heading
MAX_PROMPT_CHARS = 32_000  # ~8K tokens of prompt headroom
MAX_RESPONSE_TOKENS = 2048  # caps rambling replies from small models


@dataclass(slots=True)
class LLMStatus:
    provider: str
    model: str
    url: str
    reachable: bool
    detail: str = ""


@dataclass(slots=True)
class ResolvedLLM:
    """A chosen endpoint with everything needed to call it."""

    provider: str
    base_url: str
    model: str
    key: str
    detail: str


def _auth_headers(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"} if key.strip() else {}


def _chat_model_ids(payload: Any) -> list[str]:
    items = payload.get("data", []) if isinstance(payload, dict) else []
    names: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        name = str(item.get("id", "")).strip()
        if name and not any(marker in name.lower() for marker in EMBEDDING_MARKERS):
            names.append(name)
    return names


def _probe_models(base_url: str, key: str) -> list[str] | None:
    """Chat model ids served under ``base_url``; None when unreachable."""
    try:
        response = httpx.get(
            base_url + "/models",
            headers=_auth_headers(key),
            timeout=PROBE_TIMEOUT,
        )
        if response.status_code >= 400:
            return None
        return _chat_model_ids(response.json())
    except Exception:
        return None


def _candidates(settings: LLMSettings) -> list[LLMServer]:
    """Return the server probe list: explicit servers, then defaults.

    When ``ollama_url`` is customized, it replaces the default ollama
    entry so the custom host/port is probed.
    """
    if settings.servers:
        return settings.servers
    servers = [LLMServer(s.name, s.url, s.model) for s in DEFAULT_SERVERS]
    if settings.ollama_url != "http://127.0.0.1:11434":
        for i, srv in enumerate(servers):
            if srv.name == "ollama":
                url = settings.ollama_url
                if not url.endswith("/v1"):
                    url = url + "/v1"
                servers[i] = LLMServer("ollama", url, "")
                break
    return servers


def resolve(settings: LLMSettings) -> ResolvedLLM | None:
    """Pick an endpoint: explicit override first, then probe local servers."""
    if settings.api_url:
        base = settings.api_url.rstrip("/")
        if settings.model:
            return ResolvedLLM(
                "openai", base, settings.model, settings.api_key, "endpoint override"
            )
        models = _probe_models(base, settings.api_key)
        if models:
            return ResolvedLLM(
                "openai",
                base,
                models[0],
                settings.api_key,
                "endpoint override; model auto-detected",
            )
        return None

    for server in _candidates(settings):
        base = server.url.rstrip("/")
        models = _probe_models(base, settings.api_key)
        if models is None:
            continue
        # Use explicit model if set, else server's default model, else first served model.
        chosen_model = settings.model or server.model or models[0]
        detail = (
            f"local {server.name} server; model from config"
            if settings.model or server.model
            else f"local {server.name} server; model auto-detected"
        )
        return ResolvedLLM(server.name, base, chosen_model, settings.api_key, detail)
    return None


class LLMClient:
    def __init__(self, settings: LLMSettings | None = None) -> None:
        self.settings = settings or load_llm_settings()
        self._resolved: ResolvedLLM | None = None
        self._resolution_done = False

    def _resolve(self) -> ResolvedLLM | None:
        if not self._resolution_done:
            self._resolved = resolve(self.settings)
            # Cache only a successful resolution; retry later failures.
            self._resolution_done = self._resolved is not None
        return self._resolved

    def status(self) -> LLMStatus:
        resolved = self._resolve()
        if resolved is not None:
            return LLMStatus(
                resolved.provider,
                resolved.model,
                resolved.base_url,
                True,
                resolved.detail,
            )
        settings = self.settings
        if settings.api_url:
            return LLMStatus(
                "openai",
                settings.model,
                settings.api_url,
                False,
                "override endpoint unreachable",
            )
        probed = ", ".join(f"{s.name} {s.url}" for s in _candidates(settings))
        return LLMStatus("none", "", "", False, f"no reachable local LLM server (probed {probed})")

    def _endpoint(self) -> tuple[str, dict[str, str], str, str]:
        resolved = self._resolve()
        if resolved is None:
            probed = "; ".join(f"{s.name} {s.url}" for s in _candidates(self.settings))
            raise Ebook2PDFError(
                f"No reachable LLM server (probed {probed}). Start one of "
                "them, or set EBOOK2PDF_API_URL (plus EBOOK2PDF_API_MODEL "
                "and, for remote endpoints, EBOOK2PDF_API_KEY) to override."
            )
        base = resolved.base_url.rstrip("/")
        if base.endswith("/chat/completions"):
            url = base
        elif base.endswith("/v1"):
            url = base + "/chat/completions"
        else:
            url = base + "/v1/chat/completions"
        headers = {"Content-Type": "application/json"}
        if resolved.key.strip():
            headers["Authorization"] = f"Bearer {resolved.key}"
        return url, headers, resolved.provider, resolved.model

    def chat(self, system: str, user: str, *, timeout: float | None = None) -> str:
        url, headers, _provider, model = self._endpoint()
        if len(system) + len(user) > MAX_PROMPT_CHARS:
            # Trim to the budget so small-context models never overflow.
            # Callers tolerate a truncated (malformed) reply and keep the
            # deterministic output, so this is a safe degradation.
            user = user[: max(0, MAX_PROMPT_CHARS - len(system))]
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0,
            "stream": False,
            "max_tokens": MAX_RESPONSE_TOKENS,
        }
        response = httpx.post(
            url,
            headers=headers,
            json=payload,
            timeout=timeout or self.settings.timeout,
        )
        response.raise_for_status()
        data = response.json()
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
    # Keep the payload small for models with limited context: chapter
    # titles first, then headings, capped in count and per-item length.
    candidates.sort(key=lambda item: 0 if item[0] == "chapter" else 1)
    candidates = candidates[:MAX_TITLE_CANDIDATES]
    payload = [
        {"id": i, "text": text[:MAX_TITLE_TEXT_LEN]}
        for i, (_kind, text, _obj) in enumerate(candidates)
    ]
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
