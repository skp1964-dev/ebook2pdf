"""Comprehensive verification tests for LLM configuration.

Covers LLMSettings defaults, from_env, from_toml, find_toml_config,
load_llm_settings precedence (CLI > env > TOML > defaults), and the
DEFAULT_SERVERS probe order. These tests guard against regressions in the
LLM provider/model configuration system.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ebook2pdf.config import (
    DEFAULT_SERVERS,
    LLMSettings,
    find_toml_config,
    load_llm_settings,
)


class TestDefaultSettings:
    """LLMSettings defaults match the documented probe order."""

    def test_default_fields(self) -> None:
        s = LLMSettings()
        assert s.api_key == ""
        assert s.api_url == ""
        assert s.model == ""
        assert s.ollama_url == "http://127.0.0.1:11434"
        assert s.timeout == 60.0
        assert s.servers == []

    def test_default_servers_probe_order(self) -> None:
        """Basalt 18080 (qwen4-stp-2) first, basalt 8080 second, then ollama, strata."""
        assert len(DEFAULT_SERVERS) == 4

        basalt_18080 = DEFAULT_SERVERS[0]
        assert basalt_18080.name == "basalt"
        assert basalt_18080.url == "http://127.0.0.1:18080/v1"
        assert basalt_18080.model == "qwen4-stp-2"

        basalt_8080 = DEFAULT_SERVERS[1]
        assert basalt_8080.name == "basalt"
        assert basalt_8080.url == "http://127.0.0.1:8080/v1"
        assert basalt_8080.model == ""

        ollama = DEFAULT_SERVERS[2]
        assert ollama.name == "ollama"
        assert ollama.url == "http://127.0.0.1:11434/v1"
        assert ollama.model == ""

        strata = DEFAULT_SERVERS[3]
        assert strata.name == "strata"
        assert strata.url == "http://127.0.0.1:8090/v1"
        assert strata.model == ""


class TestFromEnv:
    """LLMSettings.from_env reads environment variables correctly."""

    def test_from_env_defaults_when_unset(self, monkeypatch: pytest.MonkeyPatch) -> None:
        for var in (
            "EBOOK2PDF_API_KEY",
            "EBOOK2PDF_API_URL",
            "EBOOK2PDF_API_MODEL",
            "EBOOK2PDF_OLLAMA_URL",
        ):
            monkeypatch.delenv(var, raising=False)
        s = LLMSettings.from_env()
        assert s.api_key == ""
        assert s.api_url == ""
        assert s.model == ""
        assert s.ollama_url == "http://127.0.0.1:11434"

    def test_from_env_reads_all_vars(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("EBOOK2PDF_API_KEY", "sk-test123")
        monkeypatch.setenv("EBOOK2PDF_API_URL", "https://api.openai.com/v1")
        monkeypatch.setenv("EBOOK2PDF_API_MODEL", "gpt-4.1-mini")
        monkeypatch.setenv("EBOOK2PDF_OLLAMA_URL", "http://custom:12345")
        s = LLMSettings.from_env()
        assert s.api_key == "sk-test123"
        assert s.api_url == "https://api.openai.com/v1"
        assert s.model == "gpt-4.1-mini"
        assert s.ollama_url == "http://custom:12345"

    def test_from_env_strips_whitespace(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("EBOOK2PDF_API_KEY", "  sk-test  ")
        monkeypatch.setenv("EBOOK2PDF_API_URL", "  http://x:1/v1  ")
        monkeypatch.setenv("EBOOK2PDF_API_MODEL", "  m  ")
        monkeypatch.setenv("EBOOK2PDF_OLLAMA_URL", "  http://y:2  ")
        s = LLMSettings.from_env()
        assert s.api_key == "sk-test"
        assert s.api_url == "http://x:1/v1"
        assert s.model == "m"
        assert s.ollama_url == "http://y:2"

    def test_from_env_ollama_url_trailing_slash_stripped(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("EBOOK2PDF_OLLAMA_URL", "http://custom:12345/")
        s = LLMSettings.from_env()
        assert s.ollama_url == "http://custom:12345"


class TestFromToml:
    """LLMSettings.from_toml parses TOML config files correctly."""

    def _write_toml(self, tmp_path: Path, content: str) -> Path:
        p = tmp_path / "ebook2pdf.toml"
        p.write_text(content)
        return p

    def test_from_toml_all_fields(self, tmp_path: Path) -> None:
        path = self._write_toml(
            tmp_path,
            """
[llm]
api_url = "http://custom:9999/v1"
model = "my-model"
api_key = "secret-key"
timeout = 30.0
ollama_url = "http://ollama:11434"

[[llm.servers]]
name = "custom-basalt"
url = "http://127.0.0.1:18080/v1"
model = "qwen4-stp-2"

[[llm.servers]]
name = "custom-ollama"
url = "http://127.0.0.1:11434/v1"
model = "llama3.2"
""",
        )
        s = LLMSettings.from_toml(path)
        assert s.api_key == "secret-key"
        assert s.api_url == "http://custom:9999/v1"
        assert s.model == "my-model"
        assert s.timeout == 30.0
        assert s.ollama_url == "http://ollama:11434"
        assert len(s.servers) == 2

        b = s.servers[0]
        assert b.name == "custom-basalt"
        assert b.url == "http://127.0.0.1:18080/v1"
        assert b.model == "qwen4-stp-2"

        o = s.servers[1]
        assert o.name == "custom-ollama"
        assert o.url == "http://127.0.0.1:11434/v1"
        assert o.model == "llama3.2"

    def test_from_toml_defaults_when_missing(self, tmp_path: Path) -> None:
        path = self._write_toml(tmp_path, "[llm]\n")
        s = LLMSettings.from_toml(path)
        assert s.api_key == ""
        assert s.api_url == ""
        assert s.model == ""
        assert s.ollama_url == "http://127.0.0.1:11434"
        assert s.timeout == 60.0
        assert s.servers == []

    def test_from_toml_url_without_v1_gets_appended(self, tmp_path: Path) -> None:
        path = self._write_toml(
            tmp_path,
            '[[llm.servers]]\nurl = "http://127.0.0.1:18080"\n',
        )
        s = LLMSettings.from_toml(path)
        assert s.servers[0].url == "http://127.0.0.1:18080/v1"

    def test_from_toml_url_ending_in_v1_not_doubled(self, tmp_path: Path) -> None:
        path = self._write_toml(
            tmp_path,
            '[[llm.servers]]\nurl = "http://127.0.0.1:18080/v1"\n',
        )
        s = LLMSettings.from_toml(path)
        assert s.servers[0].url == "http://127.0.0.1:18080/v1"

    def test_from_toml_missing_llm_section(self, tmp_path: Path) -> None:
        path = self._write_toml(tmp_path, '[other]\nkey = "value"\n')
        s = LLMSettings.from_toml(path)
        assert s.api_key == ""
        assert s.api_url == ""
        assert s.model == ""
        assert s.servers == []


class TestFindTomlConfig:
    """find_toml_config locates config files in the documented order."""

    def test_returns_none_when_no_config(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("HOME", raising=False)
        monkeypatch.chdir("/tmp")
        assert find_toml_config() is None

    def test_prefers_cwd_config(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        cwd_cfg = tmp_path / "ebook2pdf.toml"
        cwd_cfg.write_text('[llm]\nmodel = "cwd-model"\n')
        home_cfg = Path.home() / ".ebook2pdf.toml"
        if home_cfg.exists():
            home_cfg.unlink()
        monkeypatch.chdir(tmp_path)
        found = find_toml_config()
        assert found == cwd_cfg

    def test_falls_back_to_home_config(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        home_cfg = Path.home() / ".ebook2pdf.toml"
        created = False
        if not home_cfg.exists():
            home_cfg.write_text('[llm]\nmodel = "home-model"\n')
            created = True
        try:
            monkeypatch.chdir("/tmp")
            found = find_toml_config()
            assert found == home_cfg
        finally:
            if created:
                home_cfg.unlink()


class TestLoadLlmSettings:
    """load_llm_settings applies TOML, env, then defaults in precedence order."""

    def test_defaults_when_no_config_no_env(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.chdir(tmp_path)
        for var in (
            "EBOOK2PDF_API_KEY",
            "EBOOK2PDF_API_URL",
            "EBOOK2PDF_API_MODEL",
            "EBOOK2PDF_OLLAMA_URL",
        ):
            monkeypatch.delenv(var, raising=False)
        s = load_llm_settings()
        assert s.api_url == ""
        assert s.model == ""
        assert s.ollama_url == "http://127.0.0.1:11434"

    def test_env_overrides_toml(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        # TOML says model A, env says model B -> env wins
        path = tmp_path / "ebook2pdf.toml"
        path.write_text('[llm]\nmodel = "toml-model"\n')
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("EBOOK2PDF_API_MODEL", "env-model")
        s = load_llm_settings()
        assert s.model == "env-model"

    def test_env_api_url_overrides_toml(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        path = tmp_path / "ebook2pdf.toml"
        path.write_text('[llm]\napi_url = "http://toml-url/v1"\n')
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("EBOOK2PDF_API_URL", "http://env-url/v1")
        s = load_llm_settings()
        assert s.api_url == "http://env-url/v1"

    def test_env_ollama_url_overrides_toml(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        path = tmp_path / "ebook2pdf.toml"
        path.write_text('[llm]\nollama_url = "http://toml-ollama:11434"\n')
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("EBOOK2PDF_OLLAMA_URL", "http://env-ollama:11434")
        s = load_llm_settings()
        assert s.ollama_url == "http://env-ollama:11434"

    def test_env_api_key_overrides_toml(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        path = tmp_path / "ebook2pdf.toml"
        path.write_text('[llm]\napi_key = "toml-key"\n')
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("EBOOK2PDF_API_KEY", "env-key")
        s = load_llm_settings()
        assert s.api_key == "env-key"

    def test_env_timeout_not_overridden_from_toml(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        path = tmp_path / "ebook2pdf.toml"
        path.write_text("[llm]\ntimeout = 42.0\n")
        monkeypatch.chdir(tmp_path)
        for var in (
            "EBOOK2PDF_API_KEY",
            "EBOOK2PDF_API_URL",
            "EBOOK2PDF_API_MODEL",
            "EBOOK2PDF_OLLAMA_URL",
        ):
            monkeypatch.delenv(var, raising=False)
        s = load_llm_settings()
        assert s.timeout == 42.0

    def test_toml_servers_replace_defaults(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        path = tmp_path / "ebook2pdf.toml"
        path.write_text(
            '[[llm.servers]]\nname = "only-server"\nurl = "http://only:9999/v1"\nmodel = "only-model"\n'
        )
        monkeypatch.chdir(tmp_path)
        for var in (
            "EBOOK2PDF_API_KEY",
            "EBOOK2PDF_API_URL",
            "EBOOK2PDF_API_MODEL",
            "EBOOK2PDF_OLLAMA_URL",
        ):
            monkeypatch.delenv(var, raising=False)
        s = load_llm_settings()
        assert len(s.servers) == 1
        assert s.servers[0].name == "only-server"
        assert s.servers[0].url == "http://only:9999/v1"
        assert s.servers[0].model == "only-model"
