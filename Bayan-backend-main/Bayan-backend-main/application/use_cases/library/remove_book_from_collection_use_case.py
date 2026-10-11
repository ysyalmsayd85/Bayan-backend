from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.library_repo import LibraryRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class RemoveBookFromCollectionInput:
    user_id: UserId
    collection_id: str
    book_id: int


@dataclass(frozen=True)
class RemoveBookFromCollectionOutput:
    removed: bool = True


class RemoveBookFromCollectionUseCase:
    def __init__(self, library_repo: LibraryRepo) -> None:
        self._library_repo = library_repo

    async def __call__(
        self, input_dto: RemoveBookFromCollectionInput
    ) -> Result[RemoveBookFromCollectionOutput, AppError]:
        result = await self._library_repo.get_collection(input_dto.collection_id)
        if result.is_err():
            return Err(result.unwrap_err())
        collection = result.unwrap()
        if collection.user_id != input_dto.user_id:
            return Err(AppError.FORBIDDEN)
        remove_result = await self._library_repo.remove_book_from_collection(
            input_dto.collection_id,
            input_dto.book_id,
        )
        if remove_result.is_err():
            return Err(remove_result.unwrap_err())
        return Ok(RemoveBookFromCollectionOutput())
