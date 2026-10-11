from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.reader_repo import ReaderRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class AnchorOutput:
    paragraph_index: int
    start_offset: int
    end_offset: int


@dataclass(frozen=True)
class GetNoteAnchorInput:
    note_id: str
    user_id: UserId


class GetNoteAnchorUseCase:
    def __init__(self, reader_repo: ReaderRepo) -> None:
        self._reader_repo = reader_repo

    async def __call__(self, input_dto: GetNoteAnchorInput) -> Result[AnchorOutput | None, AppError]:
        result = await self._reader_repo.get_note_anchor(input_dto.note_id, input_dto.user_id)
        if result.is_err():
            return Err(result.unwrap_err())
        anchor = result.unwrap()
        if anchor is None:
            return Ok(None)
        return Ok(
            AnchorOutput(
                paragraph_index=anchor.paragraph_index,
                start_offset=anchor.start_offset,
                end_offset=anchor.end_offset,
            )
        )
