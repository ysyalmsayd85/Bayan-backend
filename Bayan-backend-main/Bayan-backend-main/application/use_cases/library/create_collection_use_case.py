from __future__ import annotations

from dataclasses import dataclass
from uuid import uuid4

from application.ports.repositories.library_repo import LibraryRepo
from domain.entities.collection import Collection
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result
from shared.time_utils import utc_now


@dataclass(frozen=True)
class CreateCollectionInput:
    user_id: UserId
    name: str
    description: str = ""


@dataclass(frozen=True)
class CreateCollectionOutput:
    id: str
    name: str
    description: str = ""
    book_count: int = 0
    created_at: str = ""


class CreateCollectionUseCase:
    def __init__(self, library_repo: LibraryRepo) -> None:
        self._library_repo = library_repo

    async def __call__(self, input_dto: CreateCollectionInput) -> Result[CreateCollectionOutput, AppError]:
        now = utc_now()
        collection_id = str(uuid4().hex)
        collection = Collection(
            id=collection_id,
            user_id=input_dto.user_id,
            name=input_dto.name,
            description=input_dto.description,
            created_at=now,
        )
        result = await self._library_repo.create_collection(collection)
        if result.is_err():
            return Err(result.unwrap_err())
        return Ok(
            CreateCollectionOutput(
                id=collection_id,
                name=input_dto.name,
                description=input_dto.description,
                created_at=now.isoformat() if hasattr(now, "isoformat") else str(now),
            )
        )
