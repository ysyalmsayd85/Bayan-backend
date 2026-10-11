from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.reader_repo import ReaderRepo
from domain.entities.reader_note import NoteAnchor
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class AnchorOutput:
    paragraph_index: int
    start_offset: int
    end_offset: int


@dataclass(frozen=True)
class UpsertNoteAnchorInput:
    note_id: str
    user_id: UserId
    paragraph_index: int
    start_offset: int
    end_offset: int


class UpsertNoteAnchorUseCase:
    def __init__(self, reader_repo: ReaderRepo) -> None:
        self._reader_repo = reader_repo

    async def __call__(self, input_dto: UpsertNoteAnchorInput) -> Result[AnchorOutput, AppError]:
        anchor = NoteAnchor(
            paragraph_index=input_dto.paragraph_index,
            start_offset=input_dto.start_offset,
            end_offset=input_dto.end_offset,
        )
        result = await self._reader_repo.upsert_note_anchor(input_dto.note_id, input_dto.user_id, anchor)
        if result.is_err():
            return Err(result.unwrap_err())
        saved = result.unwrap()
        return Ok(
            AnchorOutput(
                paragraph_index=saved.paragraph_index,
                start_offset=saved.start_offset,
                end_offset=saved.end_offset,
            )
        )
