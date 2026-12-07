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


def test_subcommand_help_aliases() -> None:
    for argv in (["convert", "--help"], ["convert", "-h"], ["help", "convert"]):
        result = runner.invoke(app, argv)
        assert result.exit_code == 0
        assert "Convert one book to PDF" in result.stdout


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
    styles = runner.invoke(app, ["styles"])
    assert styles.exit_code == 0
    assert "manning" in styles.stdout
    assert "oreilly" in styles.stdout


def test_version() -> None:
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert "ebook2pdf" in result.stdout
