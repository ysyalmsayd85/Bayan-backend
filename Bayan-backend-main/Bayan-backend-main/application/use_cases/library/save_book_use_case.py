from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.library_repo import LibraryRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class SaveBookInput:
    user_id: UserId
    book_id: int


@dataclass(frozen=True)
class SaveBookOutput:
    saved: bool


class SaveBookUseCase:
    def __init__(self, library_repo: LibraryRepo) -> None:
        self._library_repo = library_repo

    async def __call__(self, input_dto: SaveBookInput) -> Result[SaveBookOutput, AppError]:
        is_saved = await self._library_repo.is_book_saved(input_dto.user_id, input_dto.book_id)
        if is_saved.is_err():
            return Err(is_saved.unwrap_err())
        if is_saved.unwrap():
            return Ok(SaveBookOutput(saved=True))

        result = await self._library_repo.save_book(input_dto.user_id, input_dto.book_id)
        if result.is_err():
            return Err(result.unwrap_err())
        return Ok(SaveBookOutput(saved=True))
