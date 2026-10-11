from __future__ import annotations

import uuid
from dataclasses import dataclass

from application.ports.repositories.reader_repo import ReaderRepo
from domain.entities.reader_note import NoteAnchor, ReaderNote
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class AddNoteInput:
    user_id: UserId
    book_id: int
    page: int
    quote: str = ""
    note: str = ""
    color: str = "yellow"
    anchor: NoteAnchor | None = None


@dataclass(frozen=True)
class AddNoteOutput:
    id: str
    page: int
    quote: str = ""
    note: str = ""
    color: str = "yellow"
    created_at: str = ""
    anchor: NoteAnchor | None = None


class AddNoteUseCase:
    def __init__(self, reader_repo: ReaderRepo) -> None:
        self._reader_repo = reader_repo

    async def __call__(self, input_dto: AddNoteInput) -> Result[AddNoteOutput, AppError]:
        note = ReaderNote(
            id=uuid.uuid4().hex,
            user_id=input_dto.user_id,
            book_id=input_dto.book_id,
            page=input_dto.page,
            quote=input_dto.quote,
            note=input_dto.note,
            color=input_dto.color,
            anchor=input_dto.anchor,
        )
        result = await self._reader_repo.add_note(note)
        if result.is_err():
            return Err(result.unwrap_err())
        return Ok(
            AddNoteOutput(
                id=note.id,
                page=note.page,
                quote=note.quote,
                note=note.note,
                color=note.color,
                created_at=note.created_at.isoformat(),
                anchor=note.anchor,
            )
        )
