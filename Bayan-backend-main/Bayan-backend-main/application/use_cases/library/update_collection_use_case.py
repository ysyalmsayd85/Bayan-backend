from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.library_repo import LibraryRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class UpdateCollectionInput:
    user_id: UserId
    collection_id: str
    name: str | None = None
    description: str | None = None


@dataclass(frozen=True)
class UpdateCollectionOutput:
    updated: bool = True


class UpdateCollectionUseCase:
    def __init__(self, library_repo: LibraryRepo) -> None:
        self._library_repo = library_repo

    async def __call__(self, input_dto: UpdateCollectionInput) -> Result[UpdateCollectionOutput, AppError]:
        result = await self._library_repo.get_collection(input_dto.collection_id)
        if result.is_err():
            return Err(result.unwrap_err())
        collection = result.unwrap()
        if collection.user_id != input_dto.user_id:
            return Err(AppError.FORBIDDEN)
        update_result = await self._library_repo.update_collection(
            input_dto.collection_id,
            input_dto.name,
            input_dto.description,
        )
        if update_result.is_err():
            return Err(update_result.unwrap_err())
        return Ok(UpdateCollectionOutput())
