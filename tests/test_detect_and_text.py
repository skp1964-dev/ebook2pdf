from pathlib import Path

import pytest

from ebook2pdf.errors import UnsupportedFormatError
from ebook2pdf.ingest.detect import detect_source
from ebook2pdf.ingest.text import (
    canonical_lang,
    clean_heading,
    clean_prose,
    code_extension,
    detect_lang,
    heading_label,
)


def test_detection(tmp_path: Path) -> None:
    assert detect_source("https://example.com/book") == "html"
    assert detect_source(tmp_path) == "html_dir"
    assert detect_source(tmp_path / "a.epub") == "epub"
    assert detect_source(tmp_path / "a.html") == "html"
    assert detect_source(tmp_path / "a.md") == "markdown"
    assert detect_source(tmp_path / "a.mobi") == "calibre"
    with pytest.raises(UnsupportedFormatError):
        detect_source(tmp_path / "a.xyz")


def test_clean_prose() -> None:
    assert clean_prose("Framework , and us.We") == "Framework, and us. We"
    assert clean_prose("vs..NET") == "vs. .NET"
    assert clean_heading("INTRODUCTIO N") == "Introduction"
    assert clean_heading("Conclusio n") == "Conclusion"


def test_labels_and_languages() -> None:
    assert heading_label("Chapter 3: Getting Started") == ("Chapter 3", "Getting Started")
    assert heading_label("Appendix B: Glossary") == ("Appendix B", "Glossary")
    assert canonical_lang("bash") == "Bash"
    assert canonical_lang("python") == "Python"
    assert code_extension("bash") == "sh"
    assert code_extension("Python") == "py"
    assert detect_lang("from fastapi import FastAPI\napp = FastAPI()") == "Python"
    assert detect_lang("sudo apt update\npip install x") == "Bash"
    assert detect_lang('{"name": "x"}') == "JSON"
    assert detect_lang("FROM python:3.12\nWORKDIR /app") == "Dockerfile"
