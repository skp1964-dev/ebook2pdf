"""Tests for the privacy-conscious local learning journal."""

from __future__ import annotations

from pathlib import Path

import pytest

from ebook2pdf.learning import JournalError, add_entry, export_lessons, list_entries, sanitize_text


def test_sanitize_text_redacts_identifiers_and_secrets() -> None:
    text = sanitize_text(
        "See https://example.test/book?token=abc, email a.person@example.org, "
        "/home/alice/book and password=hunter2"
    )
    assert "https://" not in text
    assert "example.org" not in text
    assert "alice" not in text
    assert "hunter2" not in text
    assert "[URL]" in text
    assert "[EMAIL]" in text
    assert "[REDACTED]" in text


def test_journal_persists_sanitized_entry_and_exports_verified_only(tmp_path: Path) -> None:
    journal = tmp_path / "state" / "learning.jsonl"
    verified = add_entry(
        category="fetch",
        symptom="Crawl failed at https://example.test/private?key=abc",
        resolution="Removed a local password=secret from the test config",
        lesson="Keep the crawl bounded and verify the host/path scope first",
        verified=True,
        path=journal,
    )
    add_entry(
        category="layout",
        symptom="Unverified issue",
        resolution="A possible change",
        lesson="Do not export this yet",
        path=journal,
    )

    entries = list_entries(path=journal)
    assert len(entries) == 2
    assert entries[0] == verified
    stored = journal.read_text(encoding="utf-8")
    assert "https://example.test" not in stored
    assert "key=abc" not in stored
    assert "password=secret" not in stored

    output = tmp_path / "handoff.md"
    assert export_lessons(output, path=journal) == 1
    handoff = output.read_text(encoding="utf-8")
    assert "Keep the crawl bounded" in handoff
    assert "Unverified issue" not in handoff
    assert "[URL]" in handoff


def test_journal_requires_all_fields(tmp_path: Path) -> None:
    with pytest.raises(JournalError, match="must all be non-empty"):
        add_entry(
            category="fetch",
            symptom="",
            resolution="Fixed",
            lesson="Keep it bounded",
            path=tmp_path / "learning.jsonl",
        )


def test_malformed_journal_fails_with_line_number(tmp_path: Path) -> None:
    path = tmp_path / "learning.jsonl"
    path.write_text("not-json\n", encoding="utf-8")
    with pytest.raises(JournalError, match="line 1"):
        list_entries(path=path)
