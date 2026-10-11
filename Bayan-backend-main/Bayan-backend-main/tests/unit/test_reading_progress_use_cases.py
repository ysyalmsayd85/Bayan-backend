"""Unit tests for P1-1 reading progress + resume use cases."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from application.use_cases.reader.get_reading_progress_use_case import (
    GetReadingProgressInput,
    GetReadingProgressUseCase,
)
from application.use_cases.reader.upsert_reading_progress_use_case import (
    UpsertReadingProgressInput,
    UpsertReadingProgressUseCase,
)
from domain.entities.reading_progress import ReadingProgress
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok

USER_ID = UserId("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa1")
BOOK_ID = 42


@pytest.fixture
def reader_repo() -> MagicMock:
    repo = MagicMock()
    repo.get_reading_progress = AsyncMock()
    repo.upsert_reading_progress = AsyncMock()
    return repo


class TestGetReadingProgressUseCase:
    async def test_returns_none_when_no_progress(self, reader_repo: MagicMock) -> None:
        reader_repo.get_reading_progress.return_value = Ok(None)
        uc = GetReadingProgressUseCase(reader_repo=reader_repo)
        result = await uc(GetReadingProgressInput(user_id=USER_ID, book_id=BOOK_ID))
        assert result.is_ok()
        assert result.unwrap() is None

    async def test_returns_progress(self, reader_repo: MagicMock) -> None:
        progress = ReadingProgress(
            id="1",
            user_id=USER_ID,
            book_id=BOOK_ID,
            page=128,
            percent=42.5,
        )
        reader_repo.get_reading_progress.return_value = Ok(progress)
        uc = GetReadingProgressUseCase(reader_repo=reader_repo)
        result = await uc(GetReadingProgressInput(user_id=USER_ID, book_id=BOOK_ID))
        assert result.is_ok()
        output = result.unwrap()
        assert output is not None
        assert output.page == 128
        assert output.percent == 42.5
        assert output.updated_at

    async def test_propagates_error(self, reader_repo: MagicMock) -> None:
        reader_repo.get_reading_progress.return_value = Err(AppError.UNAVAILABLE)
        uc = GetReadingProgressUseCase(reader_repo=reader_repo)
        result = await uc(GetReadingProgressInput(user_id=USER_ID, book_id=BOOK_ID))
        assert result.is_err()
        assert result.unwrap_err() == AppError.UNAVAILABLE


class TestUpsertReadingProgressUseCase:
    async def test_creates_new_progress_when_none_exists(self, reader_repo: MagicMock) -> None:
        reader_repo.get_reading_progress.return_value = Ok(None)
        saved = ReadingProgress(
            id="abc",
            user_id=USER_ID,
            book_id=BOOK_ID,
            page=10,
            percent=3.3,
        )
        reader_repo.upsert_reading_progress.return_value = Ok(saved)
        uc = UpsertReadingProgressUseCase(reader_repo=reader_repo)
        result = await uc(UpsertReadingProgressInput(user_id=USER_ID, book_id=BOOK_ID, page=10, percent=3.3))
        assert result.is_ok()
        output = result.unwrap()
        assert output.id == "abc"
        assert output.page == 10
        reader_repo.upsert_reading_progress.assert_awaited_once()
        upserted = reader_repo.upsert_reading_progress.await_args.args[0]
        assert upserted.id  # a fresh UUID was generated
        assert upserted.page == 10

    async def test_reuses_existing_id_on_update(self, reader_repo: MagicMock) -> None:
        existing = ReadingProgress(id="keep-me", user_id=USER_ID, book_id=BOOK_ID, page=5, percent=1.0)
        reader_repo.get_reading_progress.return_value = Ok(existing)
        updated = ReadingProgress(id="keep-me", user_id=USER_ID, book_id=BOOK_ID, page=90, percent=30.0)
        reader_repo.upsert_reading_progress.return_value = Ok(updated)
        uc = UpsertReadingProgressUseCase(reader_repo=reader_repo)
        result = await uc(UpsertReadingProgressInput(user_id=USER_ID, book_id=BOOK_ID, page=90, percent=30.0))
        assert result.is_ok()
        assert result.unwrap().id == "keep-me"
        assert result.unwrap().page == 90
        upserted = reader_repo.upsert_reading_progress.await_args.args[0]
        assert upserted.id == "keep-me"

    async def test_propagates_get_error(self, reader_repo: MagicMock) -> None:
        reader_repo.get_reading_progress.return_value = Err(AppError.UNAVAILABLE)
        uc = UpsertReadingProgressUseCase(reader_repo=reader_repo)
        result = await uc(UpsertReadingProgressInput(user_id=USER_ID, book_id=BOOK_ID, page=5))
        assert result.is_err()
        assert result.unwrap_err() == AppError.UNAVAILABLE

    async def test_propagates_upsert_error(self, reader_repo: MagicMock) -> None:
        reader_repo.get_reading_progress.return_value = Ok(None)
        reader_repo.upsert_reading_progress.return_value = Err(AppError.UNAVAILABLE)
        uc = UpsertReadingProgressUseCase(reader_repo=reader_repo)
        result = await uc(UpsertReadingProgressInput(user_id=USER_ID, book_id=BOOK_ID, page=5))
        assert result.is_err()
        assert result.unwrap_err() == AppError.UNAVAILABLE
