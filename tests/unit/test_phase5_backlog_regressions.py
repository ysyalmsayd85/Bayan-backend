"""Phase 5 (backlog) regression checks — medium/low defect cleanup.

Locks in fixes for the Phase 5 backlog items that were actually addressed
in code (many were already implemented; this suite pins the ones patched
here plus guards key already-fixed items):

  * L1/LB1 — add_book_to_collection is an idempotent upsert
  * LB4/RD1 — datetime normalization (aware vs naive) in book_request/book repos
  * Low    — RegisterIn accepts display_name; chat.py span artifacts removed;
             FTS arabic_ext pinned at 0036
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[2]
_MIGRATIONS = _REPO / "migrations" / "versions"


def _read_migration(name: str) -> str:
    return (_MIGRATIONS / name).read_text(encoding="utf-8")


# ─────────────────────────────────────────────────────────────────────────────
# L1/LB1 — double-save race on library writes (idempotent upserts)
# ─────────────────────────────────────────────────────────────────────────────


class TestLibraryIdempotentWrites:
    def test_add_book_to_collection_uses_on_conflict(self) -> None:
        import infrastructure.adapters.sqlalchemy_library_repo as m

        src = textwrap.dedent(__import__("inspect").getsource(m.SqlalchemyLibraryRepo.add_book_to_collection))
        assert "on_conflict_do_nothing" in src
        assert 'index_elements=["collection_id", "book_id"]' in src

    def test_save_book_uses_on_conflict_nothing(self) -> None:
        import infrastructure.adapters.sqlalchemy_library_repo as m

        src = textwrap.dedent(__import__("inspect").getsource(m.SqlalchemyLibraryRepo.save_book))
        assert "on_conflict_do_nothing" in src


# ─────────────────────────────────────────────────────────────────────────────
# LB4/RD1 — naive vs aware datetime normalization
# ─────────────────────────────────────────────────────────────────────────────


class TestDatetimeNormalization:
    def test_book_request_save_uses_aware_utc(self) -> None:
        # save() writes to a TIMESTAMPTZ column — must be aware like save_batch().
        import infrastructure.adapters.sqlalchemy_book_request_repo as m

        src = textwrap.dedent(__import__("inspect").getsource(m.SqlalchemyBookRequestRepo.save))
        assert "datetime.now(UTC)" in src
        assert "to_naive_utc" not in src

    def test_book_request_save_batch_uses_aware_utc(self) -> None:
        import infrastructure.adapters.sqlalchemy_book_request_repo as m

        src = textwrap.dedent(__import__("inspect").getsource(m.SqlalchemyBookRequestRepo.save_batch))
        assert "datetime.now(UTC)" in src
        assert "ensure_utc" in src

    def test_book_params_fallback_is_naive_utc(self) -> None:
        # Book.added_date is TIMESTAMP WITHOUT TIME ZONE — fallback must be naive.
        import infrastructure.adapters.sqlalchemy_book_repo as m

        src = textwrap.dedent(__import__("inspect").getsource(m._book_to_params))
        assert "to_naive_utc(book.added_at)" in src
        assert "to_naive_utc(datetime.now(UTC))" in src


class TestBookRequestFindByUserAndBook:
    def test_sql_clause_is_not_double_wrapped(self) -> None:
        # `sql` is already a TextClause built above — wrapping it in text()
        # again raises `TypeError: expected string or bytes-like object` and
        # 500s every POST /requests create (browser sees a raw CORS failure).
        import infrastructure.adapters.sqlalchemy_book_request_repo as m

        src = textwrap.dedent(__import__("inspect").getsource(m.SqlalchemyBookRequestRepo.find_by_user_and_book))
        assert "session.execute(sql, params)" in src
        assert "session.execute(text(sql), params)" not in src


# ─────────────────────────────────────────────────────────────────────────────
# Low — RegisterIn accepts display_name
# ─────────────────────────────────────────────────────────────────────────────


class TestRegisterInSchema:
    def test_accepts_name(self) -> None:
        from presentation.api.auth_schema import RegisterIn

        body = RegisterIn(email="a@b.com", password="password123", name="Ali")
        assert body.name == "Ali"

    def test_accepts_display_name_alias(self) -> None:
        from presentation.api.auth_schema import RegisterIn

        body = RegisterIn(email="b@c.com", password="password123", display_name="Fouad")
        assert body.name == "Fouad"

    def test_defaults_to_empty(self) -> None:
        from presentation.api.auth_schema import RegisterIn

        body = RegisterIn(email="c@d.com", password="password123")
        assert body.name == ""


# ─────────────────────────────────────────────────────────────────────────────
# Low — chat.py LLM annotation artifacts removed
# ─────────────────────────────────────────────────────────────────────────────


class TestChatCleanup:
    def test_no_span_artifacts(self) -> None:
        src = (_REPO / "chat.py").read_text(encoding="utf-8")
        assert "start_span" not in src
        assert "end_span" not in src


# ─────────────────────────────────────────────────────────────────────────────
# Low — FTS arabic_ext pinned at 0036 (runs after 0033 trigger setup)
# ─────────────────────────────────────────────────────────────────────────────


class TestFtsArabicPinned:
    def test_0036_creates_arabic_ext(self) -> None:
        src = _read_migration("0036_fts_arabic_ext.py")
        assert "arabic_ext" in src
        assert "CREATE TEXT SEARCH CONFIGURATION" in src
        assert "to_tsvector('{config}'" in src

    def test_0036_runs_after_0033(self) -> None:
        # 0036's down_revision chain descends through 0035 → 0034 → 0033,
        # so the arabic_ext config is established after FTS trigger setup.
        src = _read_migration("0036_fts_arabic_ext.py")
        assert 'down_revision: str | None = "0035"' in src


# ─────────────────────────────────────────────────────────────────────────────
# Low — generate_erd.py is model-driven (not hand-maintained)
# ─────────────────────────────────────────────────────────────────────────────


class TestGenerateErd:
    def test_introspects_base_metadata(self) -> None:
        src = (_REPO / "scripts" / "generate_erd.py").read_text(encoding="utf-8")
        assert "Base.metadata" in src
        assert "from infrastructure.database.models import Base" in src
