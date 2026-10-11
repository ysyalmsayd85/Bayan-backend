from __future__ import annotations

import uuid
from dataclasses import dataclass

from application.ports.repositories.reader_repo import ReaderRepo
from domain.entities.reading_progress import ReadingProgress
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class UpsertReadingProgressInput:
    user_id: UserId
    book_id: int
    page: int
    percent: float = 0.0


@dataclass(frozen=True)
class UpsertReadingProgressOutput:
    id: str
    page: int
    percent: float = 0.0
    updated_at: str = ""


class UpsertReadingProgressUseCase:
    def __init__(self, reader_repo: ReaderRepo) -> None:
        self._reader_repo = reader_repo

    async def __call__(self, input_dto: UpsertReadingProgressInput) -> Result[UpsertReadingProgressOutput, AppError]:
        existing = await self._reader_repo.get_reading_progress(input_dto.user_id, input_dto.book_id)
        if existing.is_err():
            return Err(existing.unwrap_err())

        existing_obj = existing.unwrap()
        progress_id = existing_obj.id if existing_obj is not None else uuid.uuid4().hex

        progress = ReadingProgress(
            id=progress_id,
            user_id=input_dto.user_id,
            book_id=input_dto.book_id,
            page=input_dto.page,
            percent=input_dto.percent,
        )
        result = await self._reader_repo.upsert_reading_progress(progress)
        if result.is_err():
            return Err(result.unwrap_err())
        saved = result.unwrap()
        return Ok(
            UpsertReadingProgressOutput(
                id=saved.id,
                page=saved.page,
                percent=saved.percent,
                updated_at=saved.updated_at.isoformat(),
            )
        )
