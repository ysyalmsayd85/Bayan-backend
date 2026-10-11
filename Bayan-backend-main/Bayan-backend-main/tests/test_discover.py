"""Integration tests for the Discover feed (Phase 2.6)."""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from application.use_cases.discover.get_discover_feed_uc import (
    DiscoverFeedInput,
    GetDiscoverFeedUseCase,
)
from domain.entities.book import Book
from domain.entities.category import Category
from infrastructure.adapters.sqlalchemy_book_repo import SqlalchemyBookRepo
from infrastructure.adapters.sqlalchemy_category_repo import SqlalchemyCategoryRepo
from shared.ids import mk_book_id, mk_tenant_id
from shared.result import Err, Ok
from shared.tenant_context import TenantContext

TENANT = mk_tenant_id("00000000-0000-0000-0000-000000000000")


@pytest_asyncio.fixture(autouse=True)
async def requires_db(session_factory: async_sessionmaker | None) -> AsyncGenerator[None, None]:
    if session_factory is None:
        pytest.skip("Database not available — integration tests skipped")
    yield


@pytest_asyncio.fixture
async def book_repo(session_factory: async_sessionmaker) -> SqlalchemyBookRepo:
    return SqlalchemyBookRepo(session_factory)


@pytest_asyncio.fixture
async def category_repo(session_factory: async_sessionmaker) -> SqlalchemyCategoryRepo:
    return SqlalchemyCategoryRepo(session_factory)


@pytest_asyncio.fixture
async def library_repo(session_factory: async_sessionmaker):
    from infrastructure.adapters.sqlalchemy_library_repo import SqlalchemyLibraryRepo

    return SqlalchemyLibraryRepo(session_factory)


@pytest.fixture
def cache():
    mock = AsyncMock()
    mock.get.return_value = Ok(None)
    mock.set.return_value = Ok(True)
    return mock


@pytest_asyncio.fixture(autouse=True)
async def seed_data(
    session_factory: async_sessionmaker,
    book_repo: SqlalchemyBookRepo,
    category_repo: SqlalchemyCategoryRepo,
) -> AsyncGenerator[None, None]:
    TenantContext.set(TENANT)

    cat = Category(tenant_id=TENANT, id=1, name="علوم الحاسوب", parent_id=None)
    result = await category_repo.save(cat)
    assert isinstance(result, Ok)

    cat2 = Category(tenant_id=TENANT, id=2, name="برمجة", parent_id=None)
    result = await category_repo.save(cat2)
    assert isinstance(result, Ok)

    run_id = uuid.uuid4().hex[:8]
    books_data = [
        Book(
            tenant_id=TENANT,
            id=mk_book_id(i),
            title=f"كتاب {i}",
            author="د. أحمد",
            description="",
            category_id=1,
            views=100 * i,
            downloads=10 * i,
            tags="",
            book_hash=f"hash_{run_id}_{i}",
        )
        for i in range(1, 6)
    ]
    for b in books_data:
        add_result = await book_repo.add(b)
        assert isinstance(add_result, Ok)

    async with session_factory() as session:
        stmt = text("""
            INSERT INTO discover_seasonal (title, description, year, month, book_ids, sort_order)
            VALUES ('اختر الشهر', 'وصف', EXTRACT(YEAR FROM CURRENT_DATE), EXTRACT(MONTH FROM CURRENT_DATE), '{}', 1)
        """)
        await session.execute(stmt)
        await session.commit()

    yield

    TenantContext.reset()


class TestDiscoverFeedUseCase:
    async def test_feed_returns_all_sections(
        self,
        book_repo: SqlalchemyBookRepo,
        category_repo: SqlalchemyCategoryRepo,
        library_repo,
        cache,
    ) -> None:
        uc = GetDiscoverFeedUseCase(
            book_repo=book_repo, category_repo=category_repo, library_repo=library_repo, cache=cache
        )
        result = await uc(DiscoverFeedInput(user_id=None))
        assert isinstance(result, Ok)
        feed = result.unwrap().feed

        assert len(feed.trending) >= 5
        assert feed.trending[0].views >= feed.trending[1].views
        assert feed.trending[0].category == "علوم الحاسوب"

        assert len(feed.new_arrivals) >= 5

        assert len(feed.personalized) >= 3

        assert len(feed.genres) >= 1
        genre_names = [g.name for g in feed.genres]
        assert "علوم الحاسوب" in genre_names

        assert len(feed.authors) >= 1
        assert feed.authors[0].name == "د. أحمد"

        assert len(feed.seasonal) >= 1
        assert feed.seasonal[0].title == "اختر الشهر"

    async def test_feed_empty_books(
        self,
        book_repo: SqlalchemyBookRepo,
        category_repo: SqlalchemyCategoryRepo,
        library_repo,
    ) -> None:
        from unittest.mock import MagicMock

        mock_book_repo = AsyncMock()
        mock_book_repo.get_trending_books = AsyncMock(return_value=Ok([]))
        mock_book_repo.get_new_arrivals = AsyncMock(return_value=Ok([]))
        mock_book_repo.get_category_counts = AsyncMock(return_value=Ok({}))
        mock_book_repo.get_top_authors = AsyncMock(return_value=Ok([]))
        mock_book_repo.get_discover_seasonal = AsyncMock(return_value=Ok([]))
        mock_book_repo.get_by_ids = AsyncMock(return_value=Ok({}))
        mock_cat_repo = AsyncMock()
        mock_cat_repo.get_all = AsyncMock(return_value=Ok([]))
        mock_cache = AsyncMock()
        mock_cache.get.return_value = Ok(None)
        mock_cache.set.return_value = Ok(True)
        uc = GetDiscoverFeedUseCase(
            book_repo=mock_book_repo, category_repo=mock_cat_repo, library_repo=library_repo, cache=mock_cache
        )
        result = await uc(DiscoverFeedInput(user_id=None))
        assert isinstance(result, Ok)
        feed = result.unwrap().feed
        assert feed.trending == []
        assert feed.new_arrivals == []
        assert feed.genres == []
        assert feed.authors == []

    async def test_cover_color_is_present(
        self,
        book_repo: SqlalchemyBookRepo,
        category_repo: SqlalchemyCategoryRepo,
        library_repo,
        cache,
    ) -> None:
        uc = GetDiscoverFeedUseCase(
            book_repo=book_repo, category_repo=category_repo, library_repo=library_repo, cache=cache
        )
        result = await uc(DiscoverFeedInput(user_id=None))
        assert isinstance(result, Ok)
        feed = result.unwrap().feed

        for book_item in feed.trending:
            assert book_item.cover_color.from_ != ""
            assert book_item.cover_color.to != ""

        for genre in feed.genres:
            assert genre.cover_color.from_ != ""
            assert genre.cover_color.to != ""
