from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.library_repo import LibraryRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class DeleteCollectionInput:
    user_id: UserId
    collection_id: str


@dataclass(frozen=True)
class DeleteCollectionOutput:
    deleted: bool = True


class DeleteCollectionUseCase:
    def __init__(self, library_repo: LibraryRepo) -> None:
        self._library_repo = library_repo

    async def __call__(self, input_dto: DeleteCollectionInput) -> Result[DeleteCollectionOutput, AppError]:
        result = await self._library_repo.get_collection(input_dto.collection_id)
        if result.is_err():
            return Err(result.unwrap_err())
        collection = result.unwrap()
        if collection.user_id != input_dto.user_id:
            return Err(AppError.FORBIDDEN)
        delete_result = await self._library_repo.delete_collection(input_dto.collection_id)
        if delete_result.is_err():
            return Err(delete_result.unwrap_err())
        return Ok(DeleteCollectionOutput())
