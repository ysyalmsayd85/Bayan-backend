"""Use Case: Delete an individual chat message (Stage 2.6).

Deterministic soft-delete of a single owned message. The caller must own the
message (ownership is enforced in the repository WHERE clause). Returns the
number of rows marked deleted so the router can map 0 → 404.
"""

from __future__ import annotations

from application.dto.chat_dto import (
    DeleteChatMessageInput,
    DeleteChatMessageOutput,
)
from application.ports.repositories.chat_repo import ChatRepo
from shared.errors import AppError
from shared.result import Err, Ok, Result


class DeleteChatMessageUseCase:
    def __init__(self, chat_repo: ChatRepo) -> None:
        self._chat_repo = chat_repo

    async def __call__(
        self,
        input_dto: DeleteChatMessageInput,
    ) -> Result[DeleteChatMessageOutput, AppError]:
        result = await self._chat_repo.delete_message(
            input_dto.message_id,
            input_dto.user_id,
        )
        if result.is_err():
            return Err(result.unwrap_err())
        deleted = result.unwrap()
        if deleted == 0:
            return Err(AppError.NOT_FOUND)
        return Ok(DeleteChatMessageOutput(deleted_count=deleted))
