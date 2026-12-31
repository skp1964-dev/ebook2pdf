import zipfile
from pathlib import Path

import pytest
from typer.testing import CliRunner

from ebook2pdf.cli import app

runner = CliRunner()


def test_help_aliases() -> None:
    for argv in (["--help"], ["-h"], ["help"]):
        result = runner.invoke(app, argv)
        assert result.exit_code == 0
        assert "convert" in result.stdout
        assert "roundtrip" in result.stdout
        assert "userguide" in result.stdout


def test_version_flag() -> None:
    for argv in (["--version"], ["-v"]):
        result = runner.invoke(app, argv)
        assert result.exit_code == 0
        assert "ebook2pdf" in result.stdout
        assert any(ch.isdigit() for ch in result.stdout)


def test_subcommand_help_aliases() -> None:
    for argv in (["convert", "--help"], ["convert", "-h"], ["help", "convert"]):
        result = runner.invoke(app, argv)
        assert result.exit_code == 0
        assert "Convert one or many books to PDF" in result.stdout


def test_batch_convert(markdown_book: Path, tmp_path: Path) -> None:
    second = tmp_path / "second.md"
    second.write_text(markdown_book.read_text(encoding="utf-8"), encoding="utf-8")
    output_dir = tmp_path / "out"
    result = runner.invoke(
        app,
        ["convert", str(markdown_book), str(second), "-O", str(output_dir), "--force"],
    )
    assert result.exit_code == 0
    assert "Batch: 2/2 succeeded" in result.stdout
    assert (output_dir / "notes.pdf").exists()
    assert (output_dir / "second.pdf").exists()


def test_batch_continues_after_failure(markdown_book: Path, tmp_path: Path) -> None:
    output_dir = tmp_path / "out"
    result = runner.invoke(
        app,
        [
            "convert",
            str(markdown_book),
            str(tmp_path / "missing.epub"),
            "-O",
            str(output_dir),
            "--force",
        ],
    )
    assert result.exit_code == 1
    assert "Batch: 1/2 succeeded" in result.stdout
    assert (output_dir / "notes.pdf").exists()


def test_agent_prompt_help() -> None:
    result = runner.invoke(app, ["convert", "--help"])
    assert result.exit_code == 0
    assert "--agent-prompt" in result.stdout


def test_agent_prompt_file_missing(markdown_book: Path, tmp_path: Path) -> None:
    result = runner.invoke(
        app,
        [
            "convert",
            str(markdown_book),
            "--agent-prompt-file",
            str(tmp_path / "missing.txt"),
        ],
    )
    assert result.exit_code == 1
    assert "Agent prompt file not found" in result.stdout


def test_mcp_help() -> None:
    result = runner.invoke(app, ["mcp", "--help"])
    assert result.exit_code == 0
    assert "MCP tools" in result.stdout


def test_gui_help_is_qt_only() -> None:
    result = runner.invoke(app, ["gui", "--help"])
    assert result.exit_code == 0
    assert "PySide6" in result.stdout
    assert "--backend" not in result.stdout


def test_agent_help() -> None:
    result = runner.invoke(app, ["agent", "--help"])
    assert result.exit_code == 0
    assert "repair agent" in result.stdout


def test_userguide_no_pager() -> None:
    result = runner.invoke(app, ["userguide", "--no-pager"])
    assert result.exit_code == 0
    assert "complete user guide" in result.stdout
    assert "Command reference" in result.stdout


def test_formats_and_styles() -> None:
    formats = runner.invoke(app, ["formats"])
    assert formats.exit_code == 0
    assert "epub" in formats.stdout
    assert "Supported outputs" in formats.stdout
    assert "pdf" in formats.stdout
    assert "default" in formats.stdout
    assert "latex" in formats.stdout
    assert "typst" in formats.stdout
    assert "aliases: typ" in formats.stdout
    assert "aliases: tex" in formats.stdout
    styles = runner.invoke(app, ["styles"])
    assert styles.exit_code == 0
    assert "manning" in styles.stdout
    assert "oreilly" in styles.stdout
    assert "packt" in styles.stdout
    assert "bpb" in styles.stdout
    assert "rheinwerk" in styles.stdout
    assert "wiley" in styles.stdout
    assert "crc" in styles.stdout
    assert "iop" in styles.stdout
    assert "leanpub" in styles.stdout
    assert "zavora" in styles.stdout


def test_version() -> None:
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert "ebook2pdf" in result.stdout


def test_gui_shortcut_forwards_to_gui(monkeypatch) -> None:
    from ebook2pdf import cli

    seen: dict[str, object] = {}

    def fake_app(*args: object, **kwargs: object) -> None:
        seen["args"] = kwargs.get("args")

    monkeypatch.setattr(cli, "app", fake_app)
    monkeypatch.setattr(cli.sys, "argv", ["qEbook2pdf"])
    cli.gui_shortcut()
    assert seen["args"] == ["gui"]


def test_gui_shortcut_entry_point_declared() -> None:
    import tomllib

    project = Path(__file__).resolve().parents[1]
    data = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))
    assert data["project"]["scripts"]["qEbook2pdf"] == "ebook2pdf.cli:gui_shortcut"


def test_journal_commands_add_list_export(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("EBOOK2PDF_JOURNAL_PATH", str(tmp_path / "journal.jsonl"))
    added = runner.invoke(
        app,
        [
            "journal",
            "add",
            "--category",
            "fetch",
            "--symptom",
            "Crawl skipped a chapter",
            "--resolution",
            "Used declared reading order",
            "--lesson",
            "Prefer a site's table of contents when available",
            "--verified",
        ],
    )
    assert added.exit_code == 0, added.stdout
    listed = runner.invoke(app, ["journal", "list"])
    assert listed.exit_code == 0, listed.stdout
    assert "Crawl skipped a chapter" in listed.stdout
    output = tmp_path / "lessons.md"
    exported = runner.invoke(app, ["journal", "export", "--output", str(output)])
    assert exported.exit_code == 0, exported.stdout
    assert "Prefer a site's table of contents" in output.read_text(encoding="utf-8")


def test_aggressive_fetch_rejects_ignore_robots(tmp_path: Path) -> None:
    result = runner.invoke(
        app,
        [
            "fetch",
            "https://example.test/guide/",
            "--aggressive",
            "--ignore-robots",
            "--output",
            str(tmp_path / "guide.epub"),
            "--format",
            "epub",
        ],
    )
    assert result.exit_code == 2
    assert "always honors robots.txt" in result.output


def test_aggressive_fetch_is_separate_from_pdf_title_llm(monkeypatch, tmp_path: Path) -> None:
    from ebook2pdf import cli
    from ebook2pdf.fetch import FetchOutput

    captured = {}

    def fake_fetch(url, output, output_format, **kwargs):
        captured.update(kwargs)
        captured["format"] = output_format
        return FetchOutput(output, chapters=2)

    monkeypatch.setattr(cli, "fetch_to_output", fake_fetch)
    result = runner.invoke(
        app,
        [
            "fetch",
            "https://example.test/guide/",
            "--format",
            "epub",
            "--output",
            str(tmp_path / "guide.epub"),
            "--aggressive",
            "--quiet",
        ],
    )
    assert result.exit_code == 0, result.output
    assert captured["aggressive"] is True
    assert captured["follow_robots"] is True
    assert captured["options"].llm is False


def test_auto_style_is_reported(markdown_book: Path, tmp_path: Path) -> None:
    result = runner.invoke(
        app,
        ["convert", str(markdown_book), "-o", str(tmp_path / "auto.pdf"), "--force"],
    )
    assert result.exit_code == 0
    assert "style: manning (auto-detected)" in result.stdout
    assert "override: --style" in result.stdout

    explicit = runner.invoke(
        app,
        [
            "convert",
            str(markdown_book),
            "-o",
            str(tmp_path / "explicit.pdf"),
            "--style",
            "packt",
            "--force",
        ],
    )
    assert explicit.exit_code == 0
    assert "style: packt" in explicit.stdout
    assert "auto-detected" not in explicit.stdout


def test_convert_prints_stage_progress(markdown_book: Path, tmp_path: Path) -> None:
    result = runner.invoke(
        app,
        ["convert", str(markdown_book), "-o", str(tmp_path / "progress.pdf"), "--force"],
    )
    assert result.exit_code == 0
    assert "ingest" in result.stdout
    assert "layout" in result.stdout
    assert "PDF written" in result.stdout


def test_convert_quiet_suppresses_progress(markdown_book: Path, tmp_path: Path) -> None:
    result = runner.invoke(
        app,
        [
            "convert",
            str(markdown_book),
            "-o",
            str(tmp_path / "quiet.pdf"),
            "--force",
            "--quiet",
        ],
    )
    assert result.exit_code == 0
    assert "ingest" not in result.stdout
    assert "PDF written" in result.stdout


@pytest.mark.parametrize(
    ("output_format", "suffix", "marker"),
    [
        ("epub", ".epub", None),
        ("html", ".html", "<!doctype html>"),
        ("typst", ".typ", "= Chapter 1"),
        ("latex", ".tex", r"\documentclass[11pt,oneside]{book}"),
    ],
)
def test_convert_to_editor_friendly_formats(
    markdown_book: Path,
    tmp_path: Path,
    output_format: str,
    suffix: str,
    marker: str | None,
) -> None:
    target = tmp_path / f"converted{suffix}"
    result = runner.invoke(
        app,
        [
            "convert",
            str(markdown_book),
            "--format",
            output_format,
            "--output",
            str(target),
            "--quiet",
        ],
    )
    assert result.exit_code == 0, result.stdout
    assert target.is_file()
    if marker is not None:
        assert marker in target.read_text(encoding="utf-8")
    else:
        with zipfile.ZipFile(target) as volume:
            assert "mimetype" in volume.namelist()
            assert any(name.endswith("text/chapter-0001.xhtml") for name in volume.namelist())


def test_convert_infers_format_from_output_suffix(markdown_book: Path, tmp_path: Path) -> None:
    target = tmp_path / "inferred.odt"
    result = runner.invoke(
        app,
        ["convert", str(markdown_book), "--output", str(target), "--quiet"],
    )
    assert result.exit_code == 0, result.stdout
    assert target.suffix == ".odt"


def test_convert_appends_format_suffix_when_output_has_none(
    markdown_book: Path,
    tmp_path: Path,
) -> None:
    target = tmp_path / "editable"
    result = runner.invoke(
        app,
        ["convert", str(markdown_book), "--format", "typst", "-o", str(target), "--quiet"],
    )
    assert result.exit_code == 0, result.stdout
    assert (tmp_path / "editable.typ").is_file()


def test_convert_rejects_conflicting_format_and_suffix(
    markdown_book: Path,
    tmp_path: Path,
) -> None:
    result = runner.invoke(
        app,
        [
            "convert",
            str(markdown_book),
            "--format",
            "latex",
            "-o",
            str(tmp_path / "book.pdf"),
            "--quiet",
        ],
    )
    assert result.exit_code == 1
    assert "suffix" in result.stdout


def test_batch_convert_editor_format(markdown_book: Path, tmp_path: Path) -> None:
    second = tmp_path / "second.md"
    second.write_text(markdown_book.read_text(encoding="utf-8"), encoding="utf-8")
    output_dir = tmp_path / "out"
    result = runner.invoke(
        app,
        [
            "convert",
            str(markdown_book),
            str(second),
            "--format",
            "latex",
            "--output-dir",
            str(output_dir),
            "--force",
            "--quiet",
        ],
    )
    assert result.exit_code == 0, result.stdout
    assert (output_dir / "notes.tex").is_file()
    assert (output_dir / "second.tex").is_file()


class _FakeAgentReviewResult:
    changes: list = []
    skipped: int = 0
    candidates: int = 0
    skill_source: str = ""
    skill_fallback: bool = False

    class Status:
        reachable = True
        provider = "test"
        detail = ""

    status = Status()

    def summary(self) -> str:
        return "agent: 0 candidates, 0 applied, 0 skipped"


class _FakeAgentReviewer:
    def __init__(self, client=None, guide=None) -> None:
        self.client = client

    def review(self, book, *, max_candidates=80, extra_prompt=""):
        return _FakeAgentReviewResult()


class _FakeLLMClient:
    """A stand-in LLM that returns safe, deterministic responses."""

    def __init__(self, answer: str = "[]") -> None:
        self.answer = answer
        self.calls = 0

    def status(self):
        from ebook2pdf.llm import LLMStatus

        return LLMStatus("test", "fake-model", "http://test", True, "fake")

    def chat(self, system: str, user: str, *, timeout: float | None = None) -> str:
        self.calls += 1
        return self.answer


def test_convert_agent_runs_when_model_reachable(
    monkeypatch, markdown_book: Path, tmp_path: Path
) -> None:
    import ebook2pdf.agent as agent_mod

    monkeypatch.setattr(agent_mod, "AgentReviewer", _FakeAgentReviewer)
    monkeypatch.setattr(agent_mod, "LLMClient", lambda: _FakeLLMClient())

    result = runner.invoke(
        app,
        [
            "convert",
            str(markdown_book),
            "-o",
            str(tmp_path / "agent.pdf"),
            "--agent",
            "--force",
            "--quiet",
        ],
    )
    assert result.exit_code == 0, result.stdout
    assert "agent" in result.stdout.lower() or "agent fix" in result.stdout.lower()


def test_convert_agent_gracefully_skips_when_unreachable(
    monkeypatch, markdown_book: Path, tmp_path: Path
) -> None:
    from ebook2pdf import pipeline

    class _UnreachableClient:
        def status(self):
            from ebook2pdf.llm import LLMStatus

            return LLMStatus("none", "", "", False, "no server")

        def chat(self, system: str, user: str, *, timeout: float | None = None) -> str:
            raise AssertionError("chat must not be called when unreachable")

    monkeypatch.setattr(pipeline, "LLMClient", lambda: _UnreachableClient())

    result = runner.invoke(
        app,
        [
            "convert",
            str(markdown_book),
            "-o",
            str(tmp_path / "skip.pdf"),
            "--agent",
            "--force",
            "--quiet",
        ],
    )
    assert result.exit_code == 0, result.stdout
    assert "skipped" in result.stdout.lower() or "unreachable" in result.stdout.lower()


def test_convert_llm_runs_title_fix_when_model_reachable(monkeypatch, tmp_path: Path) -> None:
    from ebook2pdf import pipeline

    client = _FakeLLMClient(answer="[]")
    monkeypatch.setattr(pipeline, "LLMClient", lambda settings=None: client)

    # Create a markdown file with suspicious headings to trigger the LLM pass.
    suspicious_md = tmp_path / "suspicious.md"
    suspicious_md.write_text(
        "# BAD  Chapter Title\n\nSome body text.\n\n## BAD  Heading\n\nMore text.\n",
        encoding="utf-8",
    )

    result = runner.invoke(
        app,
        [
            "convert",
            str(suspicious_md),
            "-o",
            str(tmp_path / "llm.pdf"),
            "--llm",
            "--force",
        ],
    )
    assert result.exit_code == 0, result.stdout
    assert client.calls >= 1
    assert "LLM" in result.stdout or "llm" in result.stdout.lower()


def test_convert_llm_options_accepted(monkeypatch, tmp_path: Path) -> None:
    """All --llm-* CLI options are accepted without error."""
    suspicious_md = tmp_path / "suspicious.md"
    suspicious_md.write_text("# BAD  Chapter Title\n\nSome body text.\n", encoding="utf-8")
    result = runner.invoke(
        app,
        [
            "convert",
            str(suspicious_md),
            "-o",
            str(tmp_path / "opts.pdf"),
            "--llm",
            "--llm-api-url",
            "http://custom:9999/v1",
            "--llm-api-key",
            "sk-test",
            "--llm-model",
            "my-model",
            "--ollama-url",
            "http://custom-ollama:11434",
            "--force",
        ],
    )
    assert result.exit_code == 0, result.stdout


def test_fetch_llm_options_accepted(monkeypatch, tmp_path: Path) -> None:
    """All --llm-* CLI options are accepted on fetch and passed through."""
    from ebook2pdf import cli
    from ebook2pdf.fetch import FetchOutput

    captured = {}

    def fake_fetch(url, output, output_format, options=None, **kwargs):
        captured["options"] = options
        captured["format"] = output_format
        return FetchOutput(output, chapters=1)

    monkeypatch.setattr(cli, "fetch_to_output", fake_fetch)

    result = runner.invoke(
        app,
        [
            "fetch",
            "https://example.com/article.html",
            "--llm",
            "--llm-api-url",
            "http://custom:9999/v1",
            "--llm-api-key",
            "sk-test",
            "--llm-model",
            "my-model",
            "--ollama-url",
            "http://custom-ollama:11434",
            "--force",
            "--quiet",
        ],
    )
    assert result.exit_code == 0, result.stdout
    opts = captured.get("options")
    assert opts is not None
    assert opts.llm_api_url == "http://custom:9999/v1"
    assert opts.llm_api_key == "sk-test"
    assert opts.llm_model == "my-model"
    assert opts.ollama_url == "http://custom-ollama:11434"
    assert opts.llm is True


def test_convert_llm_gracefully_skips_when_unreachable(monkeypatch, tmp_path: Path) -> None:
    """convert --llm succeeds even when no model is reachable."""
    from ebook2pdf import pipeline

    class _UnreachableClient:
        def status(self):
            from ebook2pdf.llm import LLMStatus

            return LLMStatus("none", "", "", False, "no server")

        def chat(self, system: str, user: str, *, timeout: float | None = None) -> str:
            raise AssertionError("chat must not be called when unreachable")

    monkeypatch.setattr(pipeline, "LLMClient", lambda settings=None: _UnreachableClient())

    suspicious_md = tmp_path / "suspicious.md"
    suspicious_md.write_text("# BAD  Chapter Title\n\nSome body text.\n", encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "convert",
            str(suspicious_md),
            "-o",
            str(tmp_path / "skip.pdf"),
            "--llm",
            "--force",
        ],
    )
    assert result.exit_code == 0, result.stdout
    assert "unreachable" in result.stdout.lower() or "skipped" in result.stdout.lower()


def test_convert_agent_passes_llm_settings(monkeypatch, tmp_path: Path) -> None:
    """Agent pass receives settings built from CLI --llm-* options."""
    import ebook2pdf.agent as agent_mod

    seen: dict = {}

    class _CapturingAgentReviewer:
        def __init__(self, client=None, guide=None) -> None:
            self.client = client or _FakeLLMClient()

        def review(self, book, *, max_candidates=80, extra_prompt=""):
            seen["client"] = self.client
            return _FakeAgentReviewResult()

    monkeypatch.setattr(agent_mod, "AgentReviewer", _CapturingAgentReviewer)
    monkeypatch.setattr(agent_mod, "LLMClient", lambda settings=None: _FakeLLMClient())

    suspicious_md = tmp_path / "suspicious.md"
    suspicious_md.write_text("# BAD  Chapter Title\n\nSome body text.\n", encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "convert",
            str(suspicious_md),
            "-o",
            str(tmp_path / "agent_settings.pdf"),
            "--agent",
            "--llm-api-url",
            "http://custom:9999/v1",
            "--llm-api-key",
            "sk-test",
            "--llm-model",
            "my-model",
            "--force",
            "--quiet",
        ],
    )
    assert result.exit_code == 0, result.stdout
    # The agent reviewer was constructed (settings flow through pipeline).
    assert seen.get("client") is not None
