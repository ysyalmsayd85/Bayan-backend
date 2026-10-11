from __future__ import annotations

from dataclasses import dataclass, field

from application.ports.repositories.library_repo import LibraryRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class CollectionEntry:
    id: str
    name: str
    description: str = ""
    book_count: int = 0
    created_at: str = ""


@dataclass(frozen=True)
class ListCollectionsInput:
    user_id: UserId


@dataclass(frozen=True)
class ListCollectionsOutput:
    collections: list[CollectionEntry] = field(default_factory=list)
    total: int = 0


class ListCollectionsUseCase:
    def __init__(self, library_repo: LibraryRepo) -> None:
        self._library_repo = library_repo

    async def __call__(self, input_dto: ListCollectionsInput) -> Result[ListCollectionsOutput, AppError]:
        result = await self._library_repo.get_collections(input_dto.user_id)
        if result.is_err():
            return Err(result.unwrap_err())
        collections = result.unwrap()
        entries = [
            CollectionEntry(
                id=c.id,
                name=c.name,
                description=c.description,
                book_count=c.book_count,
                created_at=c.created_at.isoformat() if hasattr(c.created_at, "isoformat") else str(c.created_at),
            )
            for c in collections
        ]
        return Ok(ListCollectionsOutput(collections=entries, total=len(entries)))
