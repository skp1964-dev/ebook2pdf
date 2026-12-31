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
