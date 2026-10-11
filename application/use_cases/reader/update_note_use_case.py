from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.reader_repo import ReaderRepo
from domain.entities.reader_note import NoteAnchor
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class UpdateNoteInput:
    user_id: UserId
    book_id: int
    note_id: str
    quote: str | None = None
    note: str | None = None
    color: str | None = None
    anchor: NoteAnchor | None = None


@dataclass(frozen=True)
class UpdateNoteOutput:
    id: str
    page: int
    quote: str = ""
    note: str = ""
    color: str = "yellow"
    created_at: str = ""
    anchor: NoteAnchor | None = None


class UpdateNoteUseCase:
    def __init__(self, reader_repo: ReaderRepo) -> None:
        self._reader_repo = reader_repo

    async def __call__(self, input_dto: UpdateNoteInput) -> Result[UpdateNoteOutput, AppError]:
        result = await self._reader_repo.update_note(
            note_id=input_dto.note_id,
            user_id=input_dto.user_id,
            book_id=input_dto.book_id,
            quote=input_dto.quote,
            note=input_dto.note,
            color=input_dto.color,
            anchor=input_dto.anchor,
        )
        if result.is_err():
            return Err(result.unwrap_err())
        updated = result.unwrap()
        return Ok(
            UpdateNoteOutput(
                id=updated.id,
                page=updated.page,
                quote=updated.quote,
                note=updated.note,
                color=updated.color,
                created_at=updated.created_at.isoformat(),
                anchor=updated.anchor,
            )
        )
