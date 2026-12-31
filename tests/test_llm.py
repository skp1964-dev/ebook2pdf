"""LLM resolution tests: probe order, overrides, and payload caps."""

from __future__ import annotations

import json

import pytest

from ebook2pdf import llm as llm_mod
from ebook2pdf.config import LLMSettings
from ebook2pdf.errors import Ebook2PDFError
from ebook2pdf.llm import LLMClient, normalize_book_titles
from ebook2pdf.model import Book, Chapter


class FakeResponse:
    def __init__(self, payload, status: int = 200):
        self._payload = payload
        self.status_code = status

    def json(self):
        return self._payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


def models_response(*ids: str) -> FakeResponse:
    return FakeResponse({"data": [{"id": i} for i in ids]})


def chat_response(content: str = "ok") -> FakeResponse:
    return FakeResponse({"choices": [{"message": {"content": content}}]})


def install_fake_http(monkeypatch, routes: dict[str, object]):
    """Route httpx.get/post by URL substring; record call order.

    A route value of ``None`` means 'connection refused'.  Unmatched URLs
    are refused too, so unrouted servers stay unreachable.
    """
    calls: list[tuple[str, str]] = []
    posts: list[dict] = []

    def dispatch(url: str, json_body: dict | None = None) -> FakeResponse:
        calls.append(("post" if json_body is not None else "get", url))
        if json_body is not None:
            posts.append({"url": url, "json": json_body})
        for key, resp in routes.items():
            if key in url:
                if resp is None:
                    raise OSError("connection refused")
                return resp
        raise OSError("connection refused")

    def fake_get(url, headers=None, timeout=None):
        return dispatch(url)

    def fake_post(url, headers=None, json=None, timeout=None):
        response = dispatch(url, json)
        response.headers = headers  # type: ignore[attr-defined]
        return response

    monkeypatch.setattr(llm_mod.httpx, "get", fake_get)
    monkeypatch.setattr(llm_mod.httpx, "post", fake_post)
    return calls, posts


def test_probe_order_basalt_first(monkeypatch) -> None:
    calls, _ = install_fake_http(
        monkeypatch,
        {
            "127.0.0.1:18080": models_response("qwen4-stq-2", "nomic-embed-text:latest"),
            "127.0.0.1:11434": models_response("llama3"),
        },
    )
    status = LLMClient(LLMSettings()).status()
    assert status.reachable
    assert status.provider == "basalt"
    assert status.model == "qwen4-stp-2"
    assert calls[0][1].startswith("http://127.0.0.1:18080/v1")


def test_probe_basalt_8080_when_18080_down(monkeypatch) -> None:
    """Basalt at default port 8080 is probed second when 18080 is unreachable."""
    calls, _ = install_fake_http(
        monkeypatch,
        {
            "127.0.0.1:18080": None,  # connection refused
            "127.0.0.1:8080": models_response("qwen4-stp-2"),
        },
    )
    status = LLMClient(LLMSettings()).status()
    assert status.reachable
    assert status.provider == "basalt"
    assert status.model == "qwen4-stp-2"
    # 18080 attempted first, then 8080
    assert any("18080" in url for _, url in calls)
    assert any("8080" in url for _, url in calls)
    assert calls[0][1].startswith("http://127.0.0.1:18080/v1")
    assert calls[1][1].startswith("http://127.0.0.1:8080/v1")


def test_falls_back_to_ollama_and_filters_embeddings(monkeypatch) -> None:
    install_fake_http(
        monkeypatch,
        {"127.0.0.1:11434": models_response("nomic-embed-text:latest", "qwen4-stq-2")},
    )
    status = LLMClient(LLMSettings()).status()
    assert status.provider == "ollama"
    assert status.model == "qwen4-stq-2"


def test_env_model_pins_over_served_model(monkeypatch) -> None:
    install_fake_http(monkeypatch, {"127.0.0.1:18080": models_response("qwen4-stq-2")})
    status = LLMClient(LLMSettings(model="my-pinned-model")).status()
    assert status.reachable
    assert status.provider == "basalt"
    assert status.model == "my-pinned-model"


def test_url_override_skips_probing(monkeypatch) -> None:
    calls, _ = install_fake_http(monkeypatch, {"127.0.0.1:9999": models_response("remote-model")})
    settings = LLMSettings(api_url="http://127.0.0.1:9999/v1")
    status = LLMClient(settings).status()
    assert status.reachable
    assert status.provider == "openai"
    assert status.model == "remote-model"
    assert len(calls) == 1
    assert "9999" in calls[0][1]


def test_url_override_with_model_skips_all_http(monkeypatch) -> None:
    calls, _ = install_fake_http(monkeypatch, {})
    settings = LLMSettings(api_url="http://127.0.0.1:9999/v1", model="pinned")
    status = LLMClient(settings).status()
    assert status.reachable
    assert status.model == "pinned"
    assert calls == []


def test_override_unreachable(monkeypatch) -> None:
    install_fake_http(monkeypatch, {"9999": None})
    # No pinned model: the override endpoint gets probed and found down.
    client = LLMClient(LLMSettings(api_url="http://127.0.0.1:9999/v1"))
    status = client.status()
    assert not status.reachable
    assert status.detail == "override endpoint unreachable"
    with pytest.raises(Ebook2PDFError):
        client.chat("sys", "user")


def test_all_unreachable(monkeypatch) -> None:
    install_fake_http(monkeypatch, {})
    client = LLMClient(LLMSettings())
    status = client.status()
    assert not status.reachable
    assert "probed" in status.detail
    with pytest.raises(Ebook2PDFError, match="No reachable LLM server"):
        client.chat("sys", "user")


def test_ollama_url_moves_candidate(monkeypatch) -> None:
    calls, _ = install_fake_http(monkeypatch, {"127.0.0.1:12345": models_response("mymodel")})
    settings = LLMSettings(ollama_url="http://127.0.0.1:12345")
    status = LLMClient(settings).status()
    assert status.provider == "ollama"
    assert status.model == "mymodel"
    assert any("12345" in url for _kind, url in calls)


def test_chat_request_shape(monkeypatch) -> None:
    _, posts = install_fake_http(monkeypatch, {"9999": chat_response("hello")})
    settings = LLMSettings(api_url="http://127.0.0.1:9999/v1", model="m")
    answer = LLMClient(settings).chat("sys", "user")
    assert answer == "hello"
    post = posts[0]
    assert post["url"] == "http://127.0.0.1:9999/v1/chat/completions"
    payload = post["json"]
    assert payload["model"] == "m"
    assert payload["temperature"] == 0
    assert payload["max_tokens"] == llm_mod.MAX_RESPONSE_TOKENS
    assert payload["messages"][0]["role"] == "system"


def test_chat_sends_bearer_only_with_key(monkeypatch) -> None:
    seen: dict[str, dict] = {}

    def fake_get(url, headers=None, timeout=None):
        return chat_response()

    def fake_post(url, headers=None, json=None, timeout=None):
        seen["headers"] = headers or {}
        return chat_response()

    monkeypatch.setattr(llm_mod.httpx, "get", fake_get)
    monkeypatch.setattr(llm_mod.httpx, "post", fake_post)
    settings = LLMSettings(api_url="http://127.0.0.1:9999/v1", model="m")
    LLMClient(settings).chat("s", "u")
    assert "Authorization" not in seen["headers"]
    settings = LLMSettings(api_url="http://127.0.0.1:9999/v1", model="m", api_key="secret")
    LLMClient(settings).chat("s", "u")
    assert seen["headers"]["Authorization"] == "Bearer secret"


def test_chat_trims_oversized_prompt(monkeypatch) -> None:
    _, posts = install_fake_http(monkeypatch, {"9999": chat_response()})
    settings = LLMSettings(api_url="http://127.0.0.1:9999/v1", model="m")
    huge = "x" * (llm_mod.MAX_PROMPT_CHARS + 5000)
    LLMClient(settings).chat("sys", huge)
    user = posts[0]["json"]["messages"][1]["content"]
    assert len(user) <= llm_mod.MAX_PROMPT_CHARS - len("sys")


def test_title_payload_is_capped_and_chapters_first(monkeypatch) -> None:
    _, posts = install_fake_http(monkeypatch, {"9999": chat_response("[]")})
    chapters = [Chapter(title="Fine title", html="<h2>BAD  heading</h2>" * 50)]
    chapters.append(Chapter(title="BAD  chapter", html=""))
    book = Book(title="T", chapters=chapters)
    settings = LLMSettings(api_url="http://127.0.0.1:9999/v1", model="m")
    normalize_book_titles(book, LLMClient(settings))
    payload = json.loads(posts[0]["json"]["messages"][1]["content"])
    assert len(payload) == llm_mod.MAX_TITLE_CANDIDATES
    assert payload[0]["text"] == "BAD  chapter"


def test_title_text_is_truncated(monkeypatch) -> None:
    _, posts = install_fake_http(monkeypatch, {"9999": chat_response("[]")})
    long_title = "AA  " + "word " * 60
    book = Book(title="T", chapters=[Chapter(title=long_title, html="")])
    settings = LLMSettings(api_url="http://127.0.0.1:9999/v1", model="m")
    normalize_book_titles(book, LLMClient(settings))
    payload = json.loads(posts[0]["json"]["messages"][1]["content"])
    assert len(payload[0]["text"]) == llm_mod.MAX_TITLE_TEXT_LEN


def test_malformed_json_returns_empty_and_book_untouched(monkeypatch) -> None:
    """Model returns non-JSON; normalize_book_titles returns [] and leaves book unchanged."""
    _, posts = install_fake_http(monkeypatch, {"9999": chat_response("not json at all")})
    book = Book(title="T", chapters=[Chapter(title="BAD  title", html="<h2>BAD  heading</h2>")])
    settings = LLMSettings(api_url="http://127.0.0.1:9999/v1", model="m")
    changed = normalize_book_titles(book, LLMClient(settings))
    assert changed == []
    assert book.chapters[0].title == "BAD  title"  # untouched


def test_malformed_json_with_brackets_returns_empty(monkeypatch) -> None:
    """Model returns '[{' but invalid JSON; returns []."""
    _, posts = install_fake_http(monkeypatch, {"9999": chat_response("[{invalid json here")})
    book = Book(title="T", chapters=[Chapter(title="BAD  title", html="")])
    settings = LLMSettings(api_url="http://127.0.0.1:9999/v1", model="m")
    changed = normalize_book_titles(book, LLMClient(settings))
    assert changed == []


def test_empty_candidates_no_chat_call(monkeypatch) -> None:
    """No suspicious titles means no model call is made."""
    calls, _ = install_fake_http(monkeypatch, {})
    book = Book(
        title="T",
        chapters=[Chapter(title="Fine title", html="<h2>Normal heading</h2>")],
    )
    settings = LLMSettings(api_url="http://127.0.0.1:9999/v1", model="m")
    changed = normalize_book_titles(book, LLMClient(settings))
    assert changed == []
    assert calls == []  # no HTTP at all


def test_corrections_out_of_range_skipped(monkeypatch) -> None:
    """Model returns an id beyond the candidate list; it is skipped."""
    _, posts = install_fake_http(
        monkeypatch, {"9999": chat_response('[{"id": 99, "text": "Fixed"}]')}
    )
    book = Book(title="T", chapters=[Chapter(title="BAD  title", html="")])
    settings = LLMSettings(api_url="http://127.0.0.1:9999/v1", model="m")
    changed = normalize_book_titles(book, LLMClient(settings))
    assert changed == []
    assert book.chapters[0].title == "BAD  title"


def test_corrections_empty_text_skipped(monkeypatch) -> None:
    """Model returns empty corrected text; candidate is skipped."""
    _, posts = install_fake_http(monkeypatch, {"9999": chat_response('[{"id": 0, "text": ""}]')})
    book = Book(title="T", chapters=[Chapter(title="BAD  title", html="")])
    settings = LLMSettings(api_url="http://127.0.0.1:9999/v1", model="m")
    changed = normalize_book_titles(book, LLMClient(settings))
    assert changed == []
    assert book.chapters[0].title == "BAD  title"


def test_corrections_same_text_skipped(monkeypatch) -> None:
    """Model returns the same text; no change recorded."""
    _, posts = install_fake_http(
        monkeypatch, {"9999": chat_response('[{"id": 0, "text": "BAD  title"}]')}
    )
    book = Book(title="T", chapters=[Chapter(title="BAD  title", html="")])
    settings = LLMSettings(api_url="http://127.0.0.1:9999/v1", model="m")
    changed = normalize_book_titles(book, LLMClient(settings))
    assert changed == []


def test_unreachable_llm_status(monkeypatch) -> None:
    """No server reachable -> status reports unreachable, chat raises."""
    install_fake_http(monkeypatch, {})
    client = LLMClient(LLMSettings())
    status = client.status()
    assert not status.reachable
    assert status.provider == "none"
    assert "probed" in status.detail
    with pytest.raises(Ebook2PDFError, match="No reachable LLM server"):
        client.chat("sys", "user")


def test_prompt_trimming_stays_within_budget(monkeypatch) -> None:
    """Oversized user prompt is trimmed to MAX_PROMPT_CHARS."""
    _, posts = install_fake_http(monkeypatch, {"9999": chat_response("[]")})
    settings = LLMSettings(api_url="http://127.0.0.1:9999/v1", model="m")
    huge = "x" * (llm_mod.MAX_PROMPT_CHARS + 5000)
    LLMClient(settings).chat("sys", huge)
    user = posts[0]["json"]["messages"][1]["content"]
    assert len(user) <= llm_mod.MAX_PROMPT_CHARS - len("sys")


def test_suspicious_title_detection(monkeypatch) -> None:
    """Double spaces, all-caps, and camelCase-ish headings are flagged."""
    assert llm_mod._suspicious("BAD  title")  # double space
    assert llm_mod._suspicious("ALL CAPS")  # all upper
    assert llm_mod._suspicious("getAttribute")  # camelCase lower-upper-lower
    assert llm_mod._suspicious("parseXml")  # lowercase then capitals then lowercase


def test_normal_title_not_suspicious(monkeypatch) -> None:
    """Ordinary prose headings are not flagged."""
    assert not llm_mod._suspicious("Getting Started")
    assert not llm_mod._suspicious("Installation")
    assert not llm_mod._suspicious("Key Features")
