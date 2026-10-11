from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.library_repo import LibraryRepo
from shared.errors import AppError
from shared.ids import BookId, UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class RecordRecentlyViewedInput:
    user_id: UserId
    book_id: int


@dataclass(frozen=True)
class RecordRecentlyViewedOutput:
    recorded: bool = True


class RecordRecentlyViewedUseCase:
    def __init__(self, library_repo: LibraryRepo, book_repo: BookRepo) -> None:
        self._library_repo = library_repo
        self._book_repo = book_repo

    async def __call__(self, input_dto: RecordRecentlyViewedInput) -> Result[RecordRecentlyViewedOutput, AppError]:
        book_result = await self._book_repo.get_by_id(BookId(input_dto.book_id))
        if book_result.is_err():
            return Err(book_result.unwrap_err())
        if book_result.unwrap() is None:
            return Err(AppError.NOT_FOUND)
        result = await self._library_repo.record_recently_viewed(input_dto.user_id, input_dto.book_id)
        if result.is_err():
            return Err(result.unwrap_err())
        cleanup_result = await self._library_repo.cleanup_old_recently_viewed(input_dto.user_id, max_entries=50)
        if cleanup_result.is_err():
            return Err(cleanup_result.unwrap_err())
        return Ok(RecordRecentlyViewedOutput())
