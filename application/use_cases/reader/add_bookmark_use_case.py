from __future__ import annotations

import uuid
from dataclasses import dataclass

from application.ports.repositories.reader_repo import ReaderRepo
from domain.entities.bookmark import Bookmark
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class AddBookmarkInput:
    user_id: UserId
    book_id: int
    page: int
    label: str = ""


@dataclass(frozen=True)
class AddBookmarkOutput:
    id: str
    page: int
    label: str = ""
    created_at: str = ""


class AddBookmarkUseCase:
    def __init__(self, reader_repo: ReaderRepo) -> None:
        self._reader_repo = reader_repo

    async def __call__(self, input_dto: AddBookmarkInput) -> Result[AddBookmarkOutput, AppError]:
        bookmark = Bookmark(
            id=uuid.uuid4().hex,
            user_id=input_dto.user_id,
            book_id=input_dto.book_id,
            page=input_dto.page,
            label=input_dto.label,
        )
        result = await self._reader_repo.add_bookmark(bookmark)
        if result.is_err():
            return Err(result.unwrap_err())
        return Ok(
            AddBookmarkOutput(
                id=bookmark.id,
                page=bookmark.page,
                label=bookmark.label,
                created_at=bookmark.created_at.isoformat(),
            )
        )
