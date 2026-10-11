from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.library_repo import LibraryRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Ok, Result


@dataclass(frozen=True)
class UnsaveBookInput:
    user_id: UserId
    book_id: int


@dataclass(frozen=True)
class UnsaveBookOutput:
    unsaved: bool = True


class UnsaveBookUseCase:
    def __init__(self, library_repo: LibraryRepo) -> None:
        self._library_repo = library_repo

    async def __call__(self, input_dto: UnsaveBookInput) -> Result[UnsaveBookOutput, AppError]:
        result = await self._library_repo.unsave_book(input_dto.user_id, input_dto.book_id)
        if result.is_err():
            return result.map(lambda _: UnsaveBookOutput())
        return Ok(UnsaveBookOutput())
