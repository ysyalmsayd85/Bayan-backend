"""Integration tests for the F3 Author repository + book-side author linking.

Requires a live Postgres.  Skipped automatically when the session factory
cannot connect (see conftest).
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from datetime import UTC, datetime

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from domain.entities.book import Book
from infrastructure.adapters.sqlalchemy_author_repo import SqlalchemyAuthorRepo
from infrastructure.adapters.sqlalchemy_book_repo import SqlalchemyBookRepo
from shared.ids import AuthorId, BookId
from shared.pagination import Page
from shared.result import Ok
from tests.conftest import DEFAULT_TEST_TENANT

_NOW = datetime(2025, 6, 1, 12, 0, 0, tzinfo=UTC)


@pytest_asyncio.fixture(autouse=True)
async def requires_db(session_factory: async_sessionmaker | None) -> AsyncGenerator[None, None]:
    if session_factory is None:
        pytest.skip("Database not available — integration tests skipped")
    yield


@pytest_asyncio.fixture(autouse=True)
async def clean_authors(session_factory: async_sessionmaker | None) -> AsyncGenerator[None, None]:
    """Truncate books + authors before every test in this module."""
    if session_factory is None:
        yield
        return
    async with session_factory() as session:
        await session.execute(text("TRUNCATE books RESTART IDENTITY CASCADE"))
        await session.execute(text("TRUNCATE authors RESTART IDENTITY CASCADE"))
        await session.commit()
    yield


@pytest_asyncio.fixture
async def author_repo(session_factory: async_sessionmaker) -> SqlalchemyAuthorRepo:
    return SqlalchemyAuthorRepo(session_factory)


def _book(*, title: str, author: str, book_hash: str) -> Book:
    return Book(
        tenant_id=DEFAULT_TEST_TENANT,
        id=BookId(0),
        title=title,
        author=author,
        book_hash=book_hash,
        file_url="https://r2.example/b.pdf",
        file_id="fid",
        tags="رواية",
        added_at=_NOW,
        views=10,
    )


class TestGetOrCreate:
    async def test_creates_and_deduplicates(
        self, author_repo: SqlalchemyAuthorRepo, session_factory: async_sessionmaker
    ) -> None:
        first = await author_repo.get_or_create(name="  باولو كويلو ", tenant_id=DEFAULT_TEST_TENANT)
        second = await author_repo.get_or_create(name="باولو كويلو", tenant_id=DEFAULT_TEST_TENANT)

        assert isinstance(first, Ok)
        assert isinstance(second, Ok)
        assert first.unwrap().id == second.unwrap().id
        assert first.unwrap().name == "باولو كويلو"

    async def test_blank_name_rejected(self, author_repo: SqlalchemyAuthorRepo) -> None:
        result = await author_repo.get_or_create(name="   ", tenant_id=DEFAULT_TEST_TENANT)
        assert result.is_err()


class TestBookAuthorLinking:
    async def test_add_book_creates_author_and_links(
        self,
        author_repo: SqlalchemyAuthorRepo,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        add_result = await book_repo.add(_book(title="الخيميائي", author="  باولو كويلو ", book_hash="f3_link_01"))
        assert isinstance(add_result, Ok)
        book_id = add_result.unwrap()

        saved = (await book_repo.get_by_id(book_id)).unwrap()
        assert saved.author_id is not None

        author = (await author_repo.get_by_id(AuthorId(saved.author_id))).unwrap()
        assert author.name == "باولو كويلو"

        count = (await author_repo.count_books(AuthorId(saved.author_id))).unwrap()
        assert count == 1

    async def test_list_with_counts_aggregates(
        self,
        author_repo: SqlalchemyAuthorRepo,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        await book_repo.add(_book(title="أ", author="نفس المؤلف", book_hash="f3_agg_01"))
        await book_repo.add(_book(title="ب", author="نفس المؤلف", book_hash="f3_agg_02"))
        await book_repo.add(_book(title="ج", author="مؤلف آخر", book_hash="f3_agg_03"))

        result = await author_repo.list_with_counts(page=Page.first(), search="")
        # Existing author rows may exist from other tables? authors is freshly
        # truncated, so exactly two names should be present.
        items = result.unwrap().items
        by_name = {item.author.name: item.book_count for item in items}
        assert by_name.get("نفس المؤلف") == 2
        assert by_name.get("مؤلف آخر") == 1

    async def test_get_books_by_author_returns_books(
        self,
        author_repo: SqlalchemyAuthorRepo,
        book_repo: SqlalchemyBookRepo,
    ) -> None:
        await book_repo.add(_book(title="الكتاب الأول", author="المؤلف", book_hash="f3_pg_01"))
        await book_repo.add(_book(title="الكتاب الثاني", author="المؤلف", book_hash="f3_pg_02"))

        authors = (await author_repo.list_with_counts(page=Page.first(), search="المؤلف")).unwrap().items
        assert authors, "expected the author to exist"
        author_id = int(authors[0].author.id)

        page = (await book_repo.get_books_by_author(author_id, page=Page.first())).unwrap()
        assert page.total == 2
        assert {b.title for b in page.items} == {"الكتاب الأول", "الكتاب الثاني"}
        assert all(b.author_id == author_id for b in page.items)
