from pathlib import Path

import pytest

pytest.importorskip("mcp")

from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402

from ebook2pdf import mcp_server  # noqa: E402


def test_mcp_tools(markdown_book: Path, tmp_path: Path) -> None:
    listed = mcp_server.list_formats()
    assert "epub" in listed["inputs"]
    assert "pdf" in listed["outputs"]
    assert "latex" in listed["outputs"]
    info = mcp_server.skill_info()
    assert info["chars"] > 0
    inspected = mcp_server.inspect_book(str(markdown_book))
    assert inspected["title"] == "notes"
    chapter = mcp_server.read_chapter(str(markdown_book), 1, 2000)
    assert chapter["title"] == "Getting Started"
    assert "ebook2pdf" in chapter["text"]
    output = tmp_path / "mcp.pdf"
    result = mcp_server.convert_book(str(markdown_book), output=str(output), force=True)
    assert result["ok"] is True
    assert result["style"] == "manning"
    assert result["style_auto"] is True
    assert result["pages"] >= 3
    verified = mcp_server.verify_pdf(str(output))
    assert verified["ok"] is True


def test_mcp_tool_errors_are_descriptive(markdown_book: Path) -> None:
    with pytest.raises(ToolError, match="chapter must be between 1 and 1"):
        mcp_server.read_chapter(str(markdown_book), 9)


def test_mcp_doctor_returns_checks(markdown_book: Path) -> None:
    checks = mcp_server.doctor()
    assert isinstance(checks, list)
    assert checks
    for check in checks:
        assert {"name", "ok", "detail"} <= set(check)


def test_mcp_rejects_unknown_style(markdown_book: Path) -> None:
    with pytest.raises(ToolError, match="style must be one of"):
        mcp_server.convert_book(str(markdown_book), style="bogus")


def test_mcp_rejects_unknown_page_size(markdown_book: Path) -> None:
    with pytest.raises(ToolError, match="page_size must be A4, Letter or Legal"):
        mcp_server.convert_book(str(markdown_book), page_size="bogus")


def test_mcp_convert_batch(markdown_book: Path, tmp_path: Path) -> None:
    batch = mcp_server.convert_batch([str(markdown_book)], output_dir=str(tmp_path), force=True)
    assert batch["ok"] is True
    assert batch["succeeded"] == 1
    assert batch["failed"] == 0
    assert batch["items"][0]["ok"] is True
    assert batch["items"][0]["pages"] is not None


def test_mcp_roundtrip_book(markdown_book: Path) -> None:
    report = mcp_server.roundtrip_book(str(markdown_book))
    assert report["ok"] is True
    assert 0.0 <= report["text_coverage"] <= 1.0
    assert 0.0 <= report["code_coverage"] <= 1.0


def test_mcp_userguide_returns_text() -> None:
    guide = mcp_server.userguide()
    assert isinstance(guide, str)
    assert len(guide) > 0
