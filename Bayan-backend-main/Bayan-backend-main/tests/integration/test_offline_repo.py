"""Integration tests for the F4 offline download registry + reader sync deltas.

Requires a live Postgres.  Skipped automatically when the session factory
cannot connect (see conftest).
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from domain.entities.bookmark import Bookmark
from domain.entities.offline_download import DOWNLOAD_STATUS_REMOVED, OfflineDownload
from domain.entities.reader_note import ReaderNote
from domain.entities.reading_progress import ReadingProgress
from infrastructure.adapters.sqlalchemy_offline_repo import SqlalchemyOfflineRepo
from infrastructure.adapters.sqlalchemy_reader_repo import SqlalchemyReaderRepo
from shared.ids import UserId
from shared.result import Err, Ok

_USER_ID = UserId("00000000000000000000000000000011")
_OTHER_USER_ID = UserId("00000000000000000000000000000022")
_DEVICE = "phone-1"
_EPOCH = datetime(2026, 1, 1, tzinfo=UTC)


@pytest_asyncio.fixture(autouse=True)
async def requires_db(session_factory: async_sessionmaker | None) -> AsyncGenerator[None, None]:
    if session_factory is None:
        pytest.skip("Database not available — integration tests skipped")
    yield


@pytest_asyncio.fixture(autouse=True)
async def clean_tables(session_factory: async_sessionmaker | None) -> AsyncGenerator[None, None]:
    if session_factory is None:
        yield
        return
    async with session_factory() as session:
        await session.execute(text("TRUNCATE user_downloads RESTART IDENTITY CASCADE"))
        await session.execute(text("TRUNCATE reading_progress RESTART IDENTITY CASCADE"))
        await session.execute(text("TRUNCATE reader_bookmarks RESTART IDENTITY CASCADE"))
        await session.execute(text("TRUNCATE reader_notes RESTART IDENTITY CASCADE"))
        # These tables enforce FKs to user_accounts/books; seed the parent rows
        # (book 999 is intentionally absent so NOT_FOUND tests still work).
        await session.execute(
            text(
                "INSERT INTO user_accounts (id, tenant_id) "
                "VALUES (:one, :tenant), (:two, :tenant) "
                "ON CONFLICT (id) DO NOTHING"
            ),
            {"one": str(_USER_ID), "two": str(_OTHER_USER_ID), "tenant": "00000000000000000000000000000000"},
        )
        for book_id in (1, 2, 3, 7, 10, 11):
            await session.execute(
                text("INSERT INTO books (id, title) VALUES (:bid, :title) ON CONFLICT (id) DO NOTHING"),
                {"bid": book_id, "title": f"seed-book-{book_id}"},
            )
        await session.commit()
    yield


@pytest_asyncio.fixture
async def offline_repo(session_factory: async_sessionmaker) -> SqlalchemyOfflineRepo:
    return SqlalchemyOfflineRepo(session_factory)


@pytest_asyncio.fixture
async def reader_repo(session_factory: async_sessionmaker) -> SqlalchemyReaderRepo:
    return SqlalchemyReaderRepo(session_factory)


def _download(*, book_id: int, user_id: UserId = _USER_ID, device_id: str = _DEVICE) -> OfflineDownload:
    return OfflineDownload(
        id=0,
        user_id=user_id,
        book_id=book_id,
        device_id=device_id,
        file_url="https://r2.example/b.pdf",
        book_hash=f"hash-{book_id}",
        file_size_bytes=1572864,
    )


class TestOfflineRegistry:
    async def test_save_creates_row_with_identity(self, offline_repo: SqlalchemyOfflineRepo) -> None:
        result = await offline_repo.save(_download(book_id=7))

        assert isinstance(result, Ok)
        saved = result.unwrap()
        assert saved.id > 0
        assert saved.book_id == 7
        assert saved.is_active

    async def test_resave_updates_in_place(self, offline_repo: SqlalchemyOfflineRepo) -> None:
        first = (await offline_repo.save(_download(book_id=7))).unwrap()
        second = (await offline_repo.save(_download(book_id=7))).unwrap()

        assert second.id == first.id

        active = (await offline_repo.list_active(_USER_ID, device_id=_DEVICE)).unwrap()
        assert len(active) == 1

    async def test_list_active_scopes_by_device_and_user(self, offline_repo: SqlalchemyOfflineRepo) -> None:
        await offline_repo.save(_download(book_id=1))
        await offline_repo.save(_download(book_id=2, device_id="phone-2"))
        await offline_repo.save(_download(book_id=3, user_id=_OTHER_USER_ID))

        mine = (await offline_repo.list_active(_USER_ID)).unwrap()
        assert [d.book_id for d in mine] == [2, 1]

        phone1 = (await offline_repo.list_active(_USER_ID, device_id=_DEVICE)).unwrap()
        assert [d.book_id for d in phone1] == [1]

    async def test_remove_is_soft_and_idempotent(self, offline_repo: SqlalchemyOfflineRepo) -> None:
        await offline_repo.save(_download(book_id=7))

        assert (await offline_repo.remove(_USER_ID, 7, _DEVICE)).is_ok()
        assert (await offline_repo.remove(_USER_ID, 7, _DEVICE)).is_ok()

        active = (await offline_repo.list_active(_USER_ID)).unwrap()
        assert active == []

    async def test_touch_opened_updates_last_opened(self, offline_repo: SqlalchemyOfflineRepo) -> None:
        await offline_repo.save(_download(book_id=7))

        result = await offline_repo.touch_opened(_USER_ID, 7, _DEVICE)
        assert result.is_ok()

        row = (await offline_repo.get(_USER_ID, 7, _DEVICE)).unwrap()
        assert row is not None
        assert row.last_opened_at is not None

    async def test_touch_opened_missing_row_404(self, offline_repo: SqlalchemyOfflineRepo) -> None:
        result = await offline_repo.touch_opened(_USER_ID, 999, _DEVICE)
        assert isinstance(result, Err)
        from shared.errors import AppError

        assert result.unwrap_err() == AppError.NOT_FOUND

    async def test_changes_since_returns_registry_deltas(self, offline_repo: SqlalchemyOfflineRepo) -> None:
        await offline_repo.save(_download(book_id=10))
        before_remove = _EPOCH
        await offline_repo.save(_download(book_id=11))
        await offline_repo.remove(_USER_ID, 10, _DEVICE)

        changes = (await offline_repo.list_changes_since(_USER_ID, _DEVICE, before_remove)).unwrap()

        book_ids = [c.book_id for c in changes]
        assert book_ids == [11, 10]
        statuses = {c.book_id: c.status for c in changes}
        assert statuses[11] == "active"
        assert statuses[10] == DOWNLOAD_STATUS_REMOVED


class TestReaderSyncDeltas:
    async def test_delta_queries_scope_by_user_and_cursor(self, reader_repo: SqlalchemyReaderRepo) -> None:
        await reader_repo.upsert_reading_progress(
            ReadingProgress(id="rp1", user_id=_USER_ID, book_id=1, page=10, updated_at=_EPOCH)
        )
        await reader_repo.add_bookmark(Bookmark(id="bm1", user_id=_USER_ID, book_id=1, page=10, created_at=_EPOCH))
        await reader_repo.add_note(
            ReaderNote(id="n1", user_id=_USER_ID, book_id=1, page=10, quote="q", created_at=_EPOCH)
        )

        mid = _EPOCH + timedelta(hours=1)
        await reader_repo.upsert_reading_progress(
            ReadingProgress(id="rp2", user_id=_USER_ID, book_id=2, page=40, updated_at=mid)
        )
        await reader_repo.add_bookmark(Bookmark(id="bm2", user_id=_USER_ID, book_id=2, page=40, created_at=mid))
        await reader_repo.add_note(
            ReaderNote(id="n2", user_id=_USER_ID, book_id=2, page=40, quote="q2", created_at=mid)
        )

        progress = (await reader_repo.list_reading_progress_since(_USER_ID, _EPOCH + timedelta(minutes=30))).unwrap()
        bookmarks = (await reader_repo.list_bookmarks_since(_USER_ID, _EPOCH + timedelta(minutes=30))).unwrap()
        notes = (await reader_repo.list_notes_since(_USER_ID, _EPOCH + timedelta(minutes=30))).unwrap()

        assert [p.book_id for p in progress] == [2]
        assert [b.book_id for b in bookmarks] == [2]
        assert [n.book_id for n in notes] == [2]

        other = (await reader_repo.list_reading_progress_since(_OTHER_USER_ID, _EPOCH)).unwrap()
        assert other == []
