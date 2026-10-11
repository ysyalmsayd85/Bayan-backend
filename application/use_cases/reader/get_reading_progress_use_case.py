from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.reader_repo import ReaderRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class GetReadingProgressInput:
    user_id: UserId
    book_id: int


@dataclass(frozen=True)
class GetReadingProgressOutput:
    page: int
    percent: float = 0.0
    updated_at: str = ""


class GetReadingProgressUseCase:
    def __init__(self, reader_repo: ReaderRepo) -> None:
        self._reader_repo = reader_repo

    async def __call__(self, input_dto: GetReadingProgressInput) -> Result[GetReadingProgressOutput | None, AppError]:
        result = await self._reader_repo.get_reading_progress(input_dto.user_id, input_dto.book_id)
        if result.is_err():
            return Err(result.unwrap_err())
        progress = result.unwrap()
        if progress is None:
            return Ok(None)
        return Ok(
            GetReadingProgressOutput(
                page=progress.page,
                percent=progress.percent,
                updated_at=progress.updated_at.isoformat(),
            )
        )
