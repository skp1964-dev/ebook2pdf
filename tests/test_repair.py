"""Tests for the PDF-derived EPUB repair pass (ingest/repair.py)."""

from __future__ import annotations

from bs4 import BeautifulSoup, Tag

import pytest

from ebook2pdf.ingest.repair import (
    INDENT,
    Repairer,
    _indent_level,
    is_heading_p,
    looks_like_code,
    starts_code_block,
)


class TestLooksLikeCode:
    """looks_like_code identifies code-like text."""

    def test_empty_text_is_not_code(self) -> None:
        assert not looks_like_code("")
        assert not looks_like_code("   ")

    def test_code_start_chars(self) -> None:
        for ch in "#/@<{[}]":
            assert looks_like_code(ch + "rest"), f"char {ch!r}"

    def test_docker_commands(self) -> None:
        assert looks_like_code("FROM ubuntu:22.04")
        assert looks_like_code("RUN apt-get update")
        assert looks_like_code("COPY . /app")
        assert looks_like_code("EXPOSE 8080")
        assert looks_like_code("WORKDIR /app")

    def test_code_start_patterns(self) -> None:
        assert looks_like_code("import os")
        assert looks_like_code("from foo import bar")
        assert looks_like_code("def main():")
        assert looks_like_code("class Foo:")
        assert looks_like_code("async def run():")
        assert looks_like_code("return 42")
        assert looks_like_code("const x = 1")
        assert looks_like_code("let y = 2")

    def test_assignments_and_calls(self) -> None:
        assert looks_like_code("x = 1")
        assert looks_like_code("foo()")
        assert looks_like_code("bar.baz()")
        assert looks_like_code("item.key")

    def test_ending_punctuation_short(self) -> None:
        assert looks_like_code("if x:")
        assert looks_like_code("while True:")
        assert looks_like_code("def f(")
        assert looks_like_code("{")
        assert looks_like_code("};")

    def test_lowercase_identifier(self) -> None:
        assert looks_like_code("items")
        assert looks_like_code("es2021:")
        assert looks_like_code("foo_bar:")

    def test_long_prose_is_not_code(self) -> None:
        assert not looks_like_code("This is a normal sentence with more than eight words.")
        assert not looks_like_code("Another complete sentence that ends with a period.")
        assert not looks_like_code("This sentence has more than twelve words ending with a period.")
        assert not looks_like_code("Yet another longer sentence that is definitely more than twelve words here.")

    def test_code_punctuation_returns_true(self) -> None:
        assert looks_like_code("x = { y: 1 }")
        assert looks_like_code("if (x > 0) {")
        assert looks_like_code("foo()")
        assert looks_like_code("[1, 2, 3]")
        assert not looks_like_code("just plain words here without punctuation")

    def test_code_punctuation_false(self) -> None:
        assert not looks_like_code("hello world foo bar baz qux quux quuz corge grault garply waldo")


class TestStartsCodeBlock:
    """starts_code_block identifies lines that start a code block."""

    def test_empty_text(self) -> None:
        assert not starts_code_block("")

    def test_code_start_chars(self) -> None:
        for ch in "#/@<{[}]":
            assert starts_code_block(ch + "rest"), f"char {ch!r}"

    def test_closing_braces(self) -> None:
        for t in ("}", "});", "};", ")", ");", "]", "],", "},", "};"):
            assert starts_code_block(t), f"token {t!r}"

    def test_docker_commands(self) -> None:
        assert starts_code_block("RUN apt-get install")

    def test_code_start_patterns(self) -> None:
        assert starts_code_block("import os")
        assert starts_code_block("def main():")


class TestIsHeadingP:
    """is_heading_p identifies <p> tags that are actually headings."""

    def _p(self, html: str) -> Tag:
        soup = BeautifulSoup("<html><body></body></html>", "lxml")
        return soup.find("p") if False else BeautifulSoup(html, "lxml").find("p")

    def test_non_p_tag_returns_false(self) -> None:
        soup = BeautifulSoup("<h1>Title</h1>", "lxml")
        assert not is_heading_p(soup.find("h1"))

    def test_empty_text_returns_false(self) -> None:
        assert not is_heading_p(self._p("<p></p>"))

    def test_bullet_starts_returns_false(self) -> None:
        assert not is_heading_p(self._p('<p>● item</p>'))
        assert not is_heading_p(self._p('<p>• item</p>'))

    def test_language_labels_return_false(self) -> None:
        for label in ("Python", "Bash", "JavaScript", "JSON", "HTML", "CSS", "SQL", "Tree"):
            assert not is_heading_p(self._p(f"<p>{label}</p>")), f"label {label!r}"

    def test_assignment_pattern_returns_false(self) -> None:
        assert not is_heading_p(self._p("<p>x = 1</p>"))

    def test_control_flow_keywords_return_false(self) -> None:
        for kw in ("try", "else", "elif", "catch", "finally", "do", "case", "default"):
            assert not is_heading_p(self._p(f"<p>{kw} something</p>")), f"keyword {kw!r}"

    def test_docker_commands_return_false(self) -> None:
        assert not is_heading_p(self._p("<p>FROM ubuntu:22.04</p>"))

    def test_code_start_patterns_return_false(self) -> None:
        assert not is_heading_p(self._p("<p>import os</p>"))
        assert not is_heading_p(self._p("<p>def main():</p>"))

    def test_short_class_s5K_is_heading(self) -> None:
        assert is_heading_p(self._p('<p class="class_s5K-0">Chapter 1</p>'))
        assert is_heading_p(self._p('<p class="class_s9S">Short Title</p>'))

    def test_long_class_s5K_not_heading(self) -> None:
        long_text = "A" * 200
        assert not is_heading_p(self._p(f'<p class="class_s5K-0">{long_text}</p>'))

    def test_class_s4E_short_no_period(self) -> None:
        assert is_heading_p(self._p('<p class="class_s4E">Short Heading</p>'))
        assert not is_heading_p(self._p('<p class="class_s4E">Has period.</p>'))

    def test_class_s4G_short_no_period(self) -> None:
        assert is_heading_p(self._p('<p class="class_s4G">Brief</p>'))
        assert not is_heading_p(self._p('<p class="class_s4G">Too long heading here.</p>'))

    def test_title_like_short_heading(self) -> None:
        assert is_heading_p(self._p('<p class="class_s9X">Introduction</p>'))
        assert is_heading_p(self._p('<p class="class_s4J-0">1. Overview</p>'))
        assert not is_heading_p(self._p('<p class="class_s9X">Has period.</p>'))
        assert not is_heading_p(self._p('<p class="class_s9X">' + "A" * 81 + "</p>"))

    def test_indent_level(self) -> None:
        from ebook2pdf.ingest.repair import _indent_level

        assert _indent_level("class_s9U") == 0
        assert _indent_level("class_s4VC") == 2
        assert _indent_level("class_s60Y") == 3
        assert _indent_level("unknown_class") == 0


def _doc(html: str) -> tuple[str, BeautifulSoup]:
    return ("doc", BeautifulSoup(html, "lxml"))


class TestRepairer:
    """Repairer.parse reconstructs chapters from PDF-derived spine documents."""

    def test_chapter_with_h1_and_code(self) -> None:
        """h1 + language label + code paragraphs become a chapter with a code block."""
        docs = [
            _doc(
                """
                <html><body>
                <h1>Chapter 1</h1>
                <h2>Getting Started</h2>
                <p class="class_s9U">Python</p>
                <p class="class_s9U">from fastapi import FastAPI</p>
                <p class="class_s9X">app = FastAPI()</p>
                </body></html>
                """
            )
        ]
        repairer = Repairer()
        chapters = repairer.parse(docs)
        assert len(chapters) == 1
        assert chapters[0].title == "Getting Started"
        assert chapters[0].label == "Chapter 1"
        assert "from fastapi import FastAPI" in chapters[0].html
        assert 'data-lang="Python"' in chapters[0].html

    def test_appendix_h1(self) -> None:
        """h1 'Appendix A : Title' becomes an appendix chapter."""
        docs = [_doc("<html><body><h1>Appendix A : Extra Stuff</h1></body></html>")]
        repairer = Repairer()
        chapters = repairer.parse(docs)
        assert len(chapters) == 1
        assert chapters[0].label == "Appendix A"
        assert chapters[0].title == "Extra Stuff"

    def test_appendix_h2_with_h3(self) -> None:
        """h2 'Appendix A' followed by h3 becomes an appendix chapter."""
        docs = [
            _doc(
                "<html><body><h2>Appendix B</h2><h3>More Details</h3></body></html>"
            )
        ]
        repairer = Repairer()
        chapters = repairer.parse(docs)
        assert len(chapters) == 1
        assert chapters[0].label == "Appendix B"
        assert chapters[0].title == "More Details"

    def test_appendix_h2_without_h3(self) -> None:
        """h2 'Appendix A' without h3 still becomes an appendix chapter."""
        docs = [_doc("<html><body><h2>Appendix B</h2><p>Content.</p></body></html>")]
        repairer = Repairer()
        chapters = repairer.parse(docs)
        assert len(chapters) == 1
        assert chapters[0].label == "Appendix B"
        assert chapters[0].title == "Appendix B"

    def test_empty_h1_is_skipped(self) -> None:
        """An h1 with empty title is skipped (no chapter produced)."""
        docs = [_doc("<html><body><h1></h1><p>Body text.</p></body></html>")]
        repairer = Repairer()
        chapters = repairer.parse(docs)
        assert chapters == []

    def test_plain_h1_chapter(self) -> None:
        """A plain h1 becomes a chapter with title but empty label."""
        docs = [_doc("<html><body><h1>Introduction</h1><p>Body text.</p></body></html>")]
        repairer = Repairer()
        chapters = repairer.parse(docs)
        assert len(chapters) == 1
        assert chapters[0].label == ""
        assert chapters[0].title == "Introduction"

    def test_h2_only_chapter(self) -> None:
        """When no h1 exists, an h2 starts a chapter."""
        docs = [_doc("<html><body><h2>Standalone Section</h2><p>Body text.</p></body></html>")]
        repairer = Repairer()
        chapters = repairer.parse(docs)
        assert len(chapters) == 1

    def test_no_chapters_warning(self) -> None:
        """A document with no headings produces a warning."""
        docs = [_doc("<html><body><p>Just text.</p></body></html>")]
        repairer = Repairer()
        chapters = repairer.parse(docs)
        assert chapters == []
        assert "no chapters could be reconstructed" in repairer.warnings[0]

    def test_code_strong_class(self) -> None:
        """A paragraph in a strong-code class becomes a code block even without a label."""
        docs = [
            _doc(
                "<html><body><h1>Chapter 1</h1>"
                '<p class="class_s9U">import os</p>'
                "</body></html>"
            )
        ]
        repairer = Repairer()
        chapters = repairer.parse(docs)
        assert len(chapters) == 1
        assert "import os" in chapters[0].html

    def test_bullets(self) -> None:
        """Paragraphs starting with ● become a bulleted list."""
        docs = [
            _doc(
                "<html><body><h1>Chapter 1</h1>"
                '<p class="class_s4W-0">●<span> </span>FastAPI: High performance.</p>'
                '<p class="class_s4W-0">●<span> </span>React: Component based.</p>'
                "</body></html>"
            )
        ]
        repairer = Repairer()
        chapters = repairer.parse(docs)
        assert len(chapters) == 1
        html = chapters[0].html
        assert "<ul" in html
        assert "FastAPI" in html
        assert "React" in html

    def test_note_aside(self) -> None:
        """A note paragraph becomes an aside."""
        docs = [
            _doc(
                "<html><body><h1>Chapter 1</h1>"
                '<p class="class_s75X">Note: This is important.</p>'
                "</body></html>"
            )
        ]
        repairer = Repairer()
        chapters = repairer.parse(docs)
        assert len(chapters) == 1
        assert '<aside class="note"' in chapters[0].html
        assert "This is important" in chapters[0].html

    def test_table(self) -> None:
        """Tables are preserved in output."""
        docs = [
            _doc(
                "<html><body><h1>Chapter 1</h1>"
                '<table><tr><th>A</th><th>B</th></tr>'
                '<tr><td>1</td><td>2</td></tr></table>'
                "</body></html>"
            )
        ]
        repairer = Repairer()
        chapters = repairer.parse(docs)
        assert len(chapters) == 1
        assert "<table" in chapters[0].html
        assert "A" in chapters[0].html and "B" in chapters[0].html

    def test_image_skipped(self) -> None:
        """img elements are skipped (they are in the skip list at the top of _parse_blocks)."""
        docs = [_doc('<html><body><h1>Chapter 1</h1><img src="pic.png" alt="A picture"/></body></html>')]
        repairer = Repairer()
        chapters = repairer.parse(docs)
        assert len(chapters) == 1
        assert "pic.png" not in chapters[0].html

    def test_lead_class_paragraph(self) -> None:
        """Paragraphs in class_s56 or class_s6RX become lead paragraphs."""
        docs = [
            _doc(
                '<html><body><h1>Chapter 1</h1>'
                '<p class="class_s56">Lead-in text.</p>'
                "</body></html>"
            )
        ]
        repairer = Repairer()
        chapters = repairer.parse(docs)
        assert len(chapters) == 1
        assert '<p class="lead">' in chapters[0].html
        assert "Lead-in text" in chapters[0].html

    def test_div_recursion(self) -> None:
        """div/section/article elements are recursed into for their content."""
        docs = [
            _doc(
                "<html><body><h1>Chapter 1</h1>"
                "<div><h2>Section Inside Div</h2>"
                '<p class="class_s9U">print("hello")</p>'
                "</div></body></html>"
            )
        ]
        repairer = Repairer()
        chapters = repairer.parse(docs)
        assert len(chapters) == 1
        assert "print" in chapters[0].html
        assert "hello" in chapters[0].html
        assert "<h2>Section Inside Div</h2>" in chapters[0].html

    def test_hr_skipped(self) -> None:
        """hr elements are skipped without error."""
        docs = [_doc("<html><body><h1>Chapter 1</h1><hr/><p>After rule.</p></body></html>")]
        repairer = Repairer()
        chapters = repairer.parse(docs)
        assert len(chapters) == 1
        assert "After rule" in chapters[0].html

    def test_script_and_style_skipped(self) -> None:
        """script and style elements are skipped."""
        docs = [
            _doc(
                "<html><body><h1>Chapter 1</h1>"
                "<script>alert('x')</script>"
                "<style>body { color: red; }</style>"
                "<p>Body text.</p>"
                "</body></html>"
            )
        ]
        repairer = Repairer()
        chapters = repairer.parse(docs)
        assert len(chapters) == 1
        assert "Body text" in chapters[0].html
        assert "alert" not in chapters[0].html
        assert "color: red" not in chapters[0].html
