from pathlib import Path

from PIL import Image

from ebook2pdf.pipeline import ConvertOptions, convert


def test_html_directory_with_image(tmp_path: Path) -> None:
    root = tmp_path / "site"
    (root / "img").mkdir(parents=True)
    Image.new("RGB", (60, 40), (40, 120, 80)).save(root / "img" / "pic.png")
    (root / "index.html").write_text(
        """<html><body><nav>menu</nav>
        <h1>Chapter 1: Alpha</h1>
        <p>Alpha paragraph.</p>
        <img src="img/pic.png" width="400" height="200">
        <h2>Section</h2><p>Section paragraph.</p>
        </body></html>""",
        encoding="utf-8",
    )
    (root / "second.html").write_text(
        """<html><body><h1>Chapter 2: Beta</h1>
        <p>Beta paragraph.</p>
        <pre><code class="language-python">print("hi")</code></pre>
        </body></html>""",
        encoding="utf-8",
    )
    pdf = tmp_path / "site.pdf"
    result = convert(root, pdf, ConvertOptions(force=True))
    assert pdf.exists()
    assert len(result.book.chapters) >= 2
    assert result.render.verification is not None
    assert result.render.verification.ok
