from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.reader_repo import ReaderRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class DeleteNoteAnchorInput:
    note_id: str
    user_id: UserId


class DeleteNoteAnchorUseCase:
    def __init__(self, reader_repo: ReaderRepo) -> None:
        self._reader_repo = reader_repo

    async def __call__(self, input_dto: DeleteNoteAnchorInput) -> Result[None, AppError]:
        result = await self._reader_repo.delete_note_anchor(input_dto.note_id, input_dto.user_id)
        if result.is_err():
            return Err(result.unwrap_err())
        return Ok(None)
