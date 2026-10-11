"""L-20 regression test for the content-extraction candidate query join."""

from __future__ import annotations

from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_JOB_FILE = _REPO_ROOT / "infrastructure" / "jobs" / "content_extraction_job.py"


def test_candidate_query_joins_on_native_book_id() -> None:
    """Migration 0038 made book_contents.book_id INTEGER, so the LEFT JOIN
    against books.id must compare native types. The historic CAST(b.id AS TEXT)
    destroyed index usage on both sides."""
    source = _JOB_FILE.read_text(encoding="utf-8")
    assert "LEFT JOIN book_contents bc ON bc.book_id = b.id" in source
    assert "CAST(b.id AS TEXT)" not in source
    assert "bc.book_id = b.id" in source
