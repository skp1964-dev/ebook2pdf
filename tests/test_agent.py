from pathlib import Path

from ebook2pdf.agent import AgentReviewer
from ebook2pdf.llm import LLMStatus
from ebook2pdf.model import Book, Chapter
from ebook2pdf.skill import SkillGuide, load_skill_guide


class FakeClient:
    def __init__(self) -> None:
        self.last_user = ""
        self.answer = """[
          {"id": 0, "action": "set_text", "text": "Introduction"},
          {"id": 1, "action": "set_text", "text": "Key Features"},
          {"id": 2, "action": "set_language", "language": "Java"},
          {"id": 3, "action": "make_code", "language": "Python"}
        ]"""

    def status(self) -> LLMStatus:
        return LLMStatus("test", "fake", "http://test", True)

    def chat(self, system: str, user: str, *, timeout: float | None = None) -> str:
        assert "ebook2pdf" in system
        assert "Ambiguous items" in user
        self.last_user = user
        return self.answer


def test_agent_applies_json_decisions() -> None:
    chapter = Chapter(
        title="INTRODUCTIO N",
        html=(
            "<h2>Key  Features</h2>"
            "<div class='code-block' data-lang='Code'>"
            "<div class='code-head'><span class='code-lang'>Code</span></div>"
            "<pre><code>print(1)</code></pre></div>"
            "<p>def main(): return 1</p>"
        ),
    )
    book = Book(title="Test", chapters=[chapter])
    client = FakeClient()
    reviewer = AgentReviewer(
        client=client,
        guide=SkillGuide("fallback guide", None, fallback=True),
    )
    result = reviewer.review(book, extra_prompt="Use British spelling in headings.")
    assert result.candidates == 4
    assert len(result.changes) == 4
    assert chapter.title == "Introduction"
    assert "Key Features" in chapter.html
    assert 'data-lang="Python"' in chapter.html
    assert "def main(): return 1" in chapter.html
    assert "code-block" in chapter.html
    assert "Use British spelling in headings." in client.last_user


def test_skill_path_override(monkeypatch, tmp_path: Path) -> None:
    skill = tmp_path / "SKILL.md"
    skill.write_text("# custom skill", encoding="utf-8")
    monkeypatch.setenv("EBOOK2PDF_SKILL_PATH", str(skill))
    guide = load_skill_guide()
    assert guide.source == skill
    assert guide.text == "# custom skill"
    assert not guide.fallback


class FakeLayoutClient:
    def __init__(self, answer: str = '["fit_media"]') -> None:
        self.answer = answer
        self.last_user = ""
        self.calls = 0

    def status(self) -> LLMStatus:
        return LLMStatus("test", "fake", "http://test", True)

    def chat(self, system: str, user: str, *, timeout: float | None = None) -> str:
        assert "layout-repair" in system
        self.calls += 1
        self.last_user = user
        return self.answer


def test_agent_layout_review_uses_media_overflow() -> None:
    from ebook2pdf.verify import Margins, VerifyResult

    verification = VerifyResult(
        pdf=Path("book.pdf"),
        pages=20,
        margins=Margins(),
        media_out=[(8, "image", (90.7, 400.0, 630.7, 600.0))],
        images_outside=1,
    )
    client = FakeLayoutClient()
    reviewer = AgentReviewer(
        client=client,
        guide=SkillGuide("fallback guide", None, fallback=True),
    )
    result = reviewer.review_layout(
        verification,
        extra_prompt="Figures 1.8 and 1.11 extend beyond the right margin.",
    )
    assert result.actions == ["fit_media"]
    assert "images_outside" in client.last_user
    assert "Figures 1.8" in client.last_user


def test_agent_layout_review_rejects_unsafe_actions() -> None:
    from ebook2pdf.verify import Margins, VerifyResult

    verification = VerifyResult(
        pdf=Path("book.pdf"),
        pages=20,
        margins=Margins(),
        media_out=[(8, "image", (90.7, 400.0, 630.7, 600.0))],
        images_outside=1,
    )
    client = FakeLayoutClient('["rewrite_css"]')
    reviewer = AgentReviewer(
        client=client,
        guide=SkillGuide("fallback guide", None, fallback=True),
    )
    result = reviewer.review_layout(verification)
    assert result.actions == []


def test_agent_layout_review_skips_clean_verification() -> None:
    from ebook2pdf.verify import Margins, VerifyResult

    verification = VerifyResult(pdf=Path("book.pdf"), pages=20, margins=Margins())
    client = FakeLayoutClient()
    reviewer = AgentReviewer(
        client=client,
        guide=SkillGuide("fallback guide", None, fallback=True),
    )
    result = reviewer.review_layout(verification)
    assert result.actions == []
    assert client.calls == 0


def test_agent_layout_review_handles_equation_issues() -> None:
    from ebook2pdf.verify import Margins, VerifyResult

    verification = VerifyResult(
        pdf=Path("book.pdf"),
        pages=20,
        margins=Margins(),
        equation_labels=[(3, 80.8, "(0.1)")],
        equation_issues=[(3, "number", 80.8, "(0.1)")],
    )
    client = FakeLayoutClient('["align_equations"]')
    reviewer = AgentReviewer(
        client=client,
        guide=SkillGuide("fallback guide", None, fallback=True),
    )
    result = reviewer.review_layout(
        verification,
        extra_prompt="Equation numbers should be at the right margin.",
    )
    assert result.actions == ["align_equations"]
    assert "equation_issues" in client.last_user
    assert "right margin" in client.last_user
