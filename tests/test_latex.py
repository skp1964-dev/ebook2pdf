"""Tests for the LaTeX source exporter (exporters/latex.py)."""

from __future__ import annotations

from pathlib import Path

from ebook2pdf.config import Style
from ebook2pdf.exporters.latex import write_latex
from ebook2pdf.model import Book, Chapter


def _make_book(html: str, title: str = "Test Book", author: str = "Test Author") -> Book:
    return Book(
        title=title,
        author=author,
        chapters=[Chapter(title="Chapter 1", html=html)],
    )


def test_write_latex_basic_structure(tmp_path: Path) -> None:
    """LaTeX output has document class, title, author, and document environment."""
    book = _make_book("<p>Hello world.</p>")
    output = write_latex(book, tmp_path / "out.tex")
    text = output.read_text(encoding="utf-8")
    assert "\\documentclass[11pt,oneside]{book}" in text
    assert "\\title{Test Book}" in text
    assert "\\author{Test Author}" in text
    assert "\\begin{document}" in text
    assert "\\end{document}" in text
    assert "Hello world." in text


def test_write_latex_escapes_special_characters(tmp_path: Path) -> None:
    """LaTeX special characters are escaped."""
    book = _make_book("<p>Price: $10 & 50% off {braces}.</p>")
    output = write_latex(book, tmp_path / "out.tex")
    text = output.read_text(encoding="utf-8")
    assert "\\$" in text
    assert "\\&" in text
    assert "\\%" in text
    assert "\\{" in text
    assert "\\}" in text


def test_write_latex_bold_italic_code(tmp_path: Path) -> None:
    """Inline formatting maps to LaTeX commands."""
    book = _make_book(
        "<p><b>bold</b> <i>italic</i> <code>code()</code></p>",
    )
    output = write_latex(book, tmp_path / "out.tex")
    text = output.read_text(encoding="utf-8")
    assert "\\textbf{bold}" in text
    assert "\\emph{italic}" in text
    assert "\\texttt{code()}" in text


def test_write_latex_links(tmp_path: Path) -> None:
    """Hyperlinks become \\href commands."""
    book = _make_book(
        '<p>See <a href="https://example.com">Example</a>.</p>',
    )
    output = write_latex(book, tmp_path / "out.tex")
    text = output.read_text(encoding="utf-8")
    assert "\\href{https://example.com}{Example}" in text


def test_write_latex_headings(tmp_path: Path) -> None:
    """Heading tags map to section/subsection/etc."""
    book = _make_book(
        "<h1>Top Level</h1><h2>Second Level</h2><h3>Third Level</h3><h4>Fourth Level</h4>"
    )
    output = write_latex(book, tmp_path / "out.tex")
    text = output.read_text(encoding="utf-8")
    assert "\\section{Top Level}" in text
    assert "\\subsection{Second Level}" in text
    assert "\\subsubsection{Third Level}" in text
    assert "\\paragraph{Fourth Level}" in text


def test_write_latex_lists(tmp_path: Path) -> None:
    """Bullet and numbered lists become itemize/enumerate."""
    book = _make_book(
        "<ul><li>First</li><li>Second</li></ul><ol><li>One</li><li>Two</li></ol>",
    )
    output = write_latex(book, tmp_path / "out.tex")
    text = output.read_text(encoding="utf-8")
    assert "\\begin{itemize}" in text
    assert "\\end{itemize}" in text
    assert "\\begin{enumerate}" in text
    assert "\\end{enumerate}" in text


def test_write_latex_table(tmp_path: Path) -> None:
    """Tables become tabularx environments."""
    book = _make_book(
        "<table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>2</td></tr></table>",
    )
    output = write_latex(book, tmp_path / "out.tex")
    text = output.read_text(encoding="utf-8")
    assert "\\begin{tabularx}" in text
    assert "\\end{tabularx}" in text
    assert "\\hline" in text


def test_write_latex_code_block(tmp_path: Path) -> None:
    """Pre/code blocks become lstinputlisting."""
    book = _make_book(
        "<pre><code class=\"language-python\">print('hello')</code></pre>",
    )
    output = write_latex(book, tmp_path / "out.tex")
    text = output.read_text(encoding="utf-8")
    assert "\\lstinputlisting" in text


def test_write_latex_blockquote(tmp_path: Path) -> None:
    """Blockquotes become quote environments."""
    book = _make_book("<blockquote><p>Quoted text.</p></blockquote>")
    output = write_latex(book, tmp_path / "out.tex")
    text = output.read_text(encoding="utf-8")
    assert "\\begin{quote}" in text
    assert "\\end{quote}" in text


def test_write_latex_horizontal_rule(tmp_path: Path) -> None:
    """HR becomes a rule."""
    book = _make_book("<hr/>")
    output = write_latex(book, tmp_path / "out.tex")
    text = output.read_text(encoding="utf-8")
    assert "\\rule{\\linewidth}{0.4pt}" in text


def test_write_latex_sup_sub(tmp_path: Path) -> None:
    """Superscript and subscript map to LaTeX commands."""
    book = _make_book("<p>x<sup>2</sup> and H<sub>2</sub>O</p>")
    output = write_latex(book, tmp_path / "out.tex")
    text = output.read_text(encoding="utf-8")
    assert "\\textsuperscript{2}" in text
    assert "\\textsubscript{2}" in text


def test_write_latex_multiple_chapters(tmp_path: Path) -> None:
    """Multiple chapters each get a chapter command."""
    book = Book(
        title="Multi",
        chapters=[
            Chapter(title="Chapter One", html="<p>First.</p>"),
            Chapter(title="Chapter Two", html="<p>Second.</p>"),
        ],
    )
    output = write_latex(book, tmp_path / "out.tex")
    text = output.read_text(encoding="utf-8")
    assert "\\chapter{Chapter One}" in text
    assert "\\chapter{Chapter Two}" in text
    assert text.count("\\chapter{") == 2


def test_write_latex_br_tag(tmp_path: Path) -> None:
    """<br> becomes a line break."""
    book = _make_book("<p>Line one<br>Line two</p>")
    output = write_latex(book, tmp_path / "out.tex")
    text = output.read_text(encoding="utf-8")
    assert "\\\\ " in text


def test_write_latex_image_no_path(tmp_path: Path) -> None:
    """Image with no src path falls back to alt text emphasis."""
    book = _make_book('<p><img alt="A picture"/></p>')
    output = write_latex(book, tmp_path / "out.tex")
    text = output.read_text(encoding="utf-8")
    assert "\\emph{[Image: A picture]}" in text


def test_write_latex_image_no_alt_no_path(tmp_path: Path) -> None:
    """Image with no src and no alt produces empty output."""
    book = _make_book("<p><img/></p>")
    output = write_latex(book, tmp_path / "out.tex")
    text = output.read_text(encoding="utf-8")
    assert "Image" not in text


def test_write_latex_relative_link(tmp_path: Path) -> None:
    """Non-http href renders as plain content."""
    book = _make_book('<p>See <a href="page2.html">next page</a>.</p>')
    output = write_latex(book, tmp_path / "out.tex")
    text = output.read_text(encoding="utf-8")
    assert "next page" in text
    assert "\\href" not in text


def test_write_latex_strike_tags(tmp_path: Path) -> None:
    """s, del, strike tags pass content through unchanged."""
    book = _make_book("<p><s>struck</s> <del>deleted</del> <strike>lined</strike></p>")
    output = write_latex(book, tmp_path / "out.tex")
    text = output.read_text(encoding="utf-8")
    assert "struck" in text
    assert "deleted" in text
    assert "lined" in text


def test_write_latex_nested_lists(tmp_path: Path) -> None:
    """Nested lists render both outer and inner environments."""
    book = _make_book("<ul><li>Outer<li><ul><li>Inner</li></ul></li></ul>")
    output = write_latex(book, tmp_path / "out.tex")
    text = output.read_text(encoding="utf-8")
    assert "\\begin{itemize}" in text
    assert "\\end{itemize}" in text
    assert "Outer" in text
    assert "Inner" in text


def test_write_latex_table_empty_columns(tmp_path: Path) -> None:
    """Table with more columns than cells renders empty cells."""
    book = _make_book("<table><tr><th>A</th></tr><tr><td>1</td><td>2</td></tr></table>")
    output = write_latex(book, tmp_path / "out.tex")
    text = output.read_text(encoding="utf-8")
    assert "\\begin{tabularx}" in text
    assert "A" in text


def test_write_latex_code_language_aliases(tmp_path: Path) -> None:
    """Code language aliases map correctly, including empty values."""
    for html, lang in [
        ('<pre><code class="language-py">x = 1</code></pre>', "Python"),
        ('<pre><code class="language-js">let x;</code></pre>', "JavaScript"),
        ('<pre><code class="language-json">{"a":1}</code></pre>', ""),
        ('<pre><code class="language-rust">fn main() {}</code></pre>', ""),
    ]:
        book = _make_book(html)
        output = write_latex(book, tmp_path / "out.tex")
        text = output.read_text(encoding="utf-8")
        assert "\\lstinputlisting" in text
        if lang:
            assert f"[language={{{lang}}}]" in text
        else:
            assert "[language=" not in text


def test_write_latex_heading_h5_h6(tmp_path: Path) -> None:
    """h5 and h6 map to subparagraph."""
    book = _make_book("<h5>Fifth</h5><h6>Sixth</h6>")
    output = write_latex(book, tmp_path / "out.tex")
    text = output.read_text(encoding="utf-8")
    assert "\\subparagraph{Fifth}" in text
    assert "\\subparagraph{Sixth}" in text


def test_write_latex_figure_and_figcaption(tmp_path: Path) -> None:
    """Figure and figcaption render correctly."""
    book = _make_book('<figure><img src="pic.png"/><figcaption>A caption.</figcaption></figure>')
    output = write_latex(book, tmp_path / "out.tex")
    text = output.read_text(encoding="utf-8")
    assert "\\begin{figure}[htbp]" in text
    assert "\\caption{A caption.}" in text


def test_write_latex_cover_image(tmp_path: Path) -> None:
    """Cover image is embedded when present via assets_dir."""
    cover = tmp_path / "cover.jpg"
    cover.write_bytes(b"fake cover")
    book = _make_book("<p>Body.</p>")
    book.cover_path = cover
    output = write_latex(book, tmp_path / "out.tex", assets_dir=tmp_path)
    text = output.read_text(encoding="utf-8")
    assert "\\begin{figure}[p]" in text
    assert "\\includegraphics" in text


def test_write_latex_style_projects_geometry_and_centered_title(tmp_path: Path) -> None:
    """A selected style projects page margins; the book class centers titles."""
    book = _make_book("<p>Hello world.</p>")
    output = write_latex(book, tmp_path / "styled.tex", style=Style.PACKT)
    text = output.read_text(encoding="utf-8")
    assert "\\usepackage[top=2.35cm,bottom=2.35cm,left=2.0cm,right=2.0cm]{geometry}" in text
    assert "\\title{Test Book}" in text
    assert "\\author{Test Author}" in text


def test_write_latex_left_title_styles_raggedset_title_block(tmp_path: Path) -> None:
    """O'Reilly and Rheinwerk left-set the title and author block."""
    book = _make_book("<p>Hello world.</p>")
    output = write_latex(book, tmp_path / "rheinwerk.tex", style=Style.RHEINWERK)
    text = output.read_text(encoding="utf-8")
    assert "\\usepackage[top=2.4cm,bottom=2.4cm,left=2.1cm,right=2.1cm]{geometry}" in text
    assert "\\title{\\raggedright Test Book}" in text
    assert "\\author{\\parbox{\\linewidth}{\\raggedright Test Author}}" in text


def test_write_latex_without_style_has_no_geometry_package(tmp_path: Path) -> None:
    """Without a style the preamble keeps its historical package list."""
    book = _make_book("<p>Hello world.</p>")
    output = write_latex(book, tmp_path / "plain.tex")
    text = output.read_text(encoding="utf-8")
    assert "geometry" not in text
