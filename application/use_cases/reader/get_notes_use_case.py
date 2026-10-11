from __future__ import annotations

from dataclasses import dataclass, field

from application.ports.repositories.reader_repo import ReaderRepo
from domain.entities.reader_note import NoteAnchor
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class NoteEntry:
    id: str
    page: int
    quote: str = ""
    note: str = ""
    color: str = "yellow"
    created_at: str = ""
    anchor: NoteAnchor | None = None


@dataclass(frozen=True)
class GetNotesInput:
    user_id: UserId
    book_id: int


@dataclass(frozen=True)
class GetNotesOutput:
    notes: list[NoteEntry] = field(default_factory=list)
    total: int = 0


class GetNotesUseCase:
    def __init__(self, reader_repo: ReaderRepo) -> None:
        self._reader_repo = reader_repo

    async def __call__(self, input_dto: GetNotesInput) -> Result[GetNotesOutput, AppError]:
        result = await self._reader_repo.get_notes(input_dto.user_id, input_dto.book_id)
        if result.is_err():
            return Err(result.unwrap_err())
        notes = result.unwrap()
        entries = [
            NoteEntry(
                id=n.id,
                page=n.page,
                quote=n.quote,
                note=n.note,
                color=n.color,
                created_at=n.created_at.isoformat(),
                anchor=n.anchor,
            )
            for n in notes
        ]
        return Ok(GetNotesOutput(notes=entries, total=len(entries)))
