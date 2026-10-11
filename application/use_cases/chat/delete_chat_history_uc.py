from __future__ import annotations

from application.dto.chat_dto import (
    DeleteChatHistoryInput,
    DeleteChatHistoryOutput,
)
from application.ports.repositories.chat_repo import ChatRepo
from shared.errors import AppError
from shared.result import Err, Ok, Result


class DeleteChatHistoryUseCase:
    def __init__(self, chat_repo: ChatRepo) -> None:
        self._chat_repo = chat_repo

    async def __call__(
        self,
        input_dto: DeleteChatHistoryInput,
    ) -> Result[DeleteChatHistoryOutput, AppError]:
        result = await self._chat_repo.delete_by_user(
            input_dto.user_id,
            conversation_id=input_dto.conversation_id,
        )
        if result.is_err():
            return Err(result.unwrap_err())
        return Ok(DeleteChatHistoryOutput(deleted_count=result.unwrap()))
