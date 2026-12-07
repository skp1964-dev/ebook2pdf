"""Locate and load the opencode ``ebook2pdf`` repair skill."""

from __future__ import annotations

import os
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path


@dataclass(slots=True)
class SkillGuide:
    text: str
    source: Path | None
    fallback: bool = False


def _normalise(value: str) -> Path:
    path = Path(value).expanduser()
    if path.is_dir():
        path = path / "SKILL.md"
    return path


def skill_candidates() -> list[Path]:
    candidates: list[Path] = []
    env = os.environ.get("EBOOK2PDF_SKILL_PATH", "").strip()
    if env:
        candidates.append(_normalise(env))
    candidates.append(Path.home() / ".config" / "opencode" / "skills" / "ebook2pdf" / "SKILL.md")
    candidates.append(Path.home() / "dotfiles" / "skills" / "ebook2pdf" / "SKILL.md")
    return candidates


def find_skill_path() -> Path | None:
    for path in skill_candidates():
        if path.is_file():
            return path
    return None


def load_skill_guide() -> SkillGuide:
    path = find_skill_path()
    if path is not None:
        return SkillGuide(
            text=path.read_text(encoding="utf-8", errors="replace"),
            source=path,
            fallback=False,
        )
    try:
        text = files("ebook2pdf").joinpath("AGENT_GUIDE.md").read_text(encoding="utf-8")
    except (FileNotFoundError, ModuleNotFoundError):
        text = (
            "You are the optional ebook2pdf repair agent. Return only a JSON "
            "array of decisions. Never rewrite normal prose."
        )
    return SkillGuide(text=text, source=None, fallback=True)
