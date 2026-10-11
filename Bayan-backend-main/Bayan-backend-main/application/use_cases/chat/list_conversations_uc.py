from __future__ import annotations

from application.dto.chat_dto import (
    ListConversationsInput,
    ListConversationsOutput,
)
from application.ports.repositories.conversation_repo import ConversationRepo
from shared.errors import AppError
from shared.result import Err, Ok, Result


class ListConversationsUseCase:
    def __init__(self, conversation_repo: ConversationRepo) -> None:
        self._conversation_repo = conversation_repo

    async def __call__(
        self,
        input_dto: ListConversationsInput,
    ) -> Result[ListConversationsOutput, AppError]:
        result = await self._conversation_repo.list_for_user(
            user_id=input_dto.user_id,
            include_archived=input_dto.include_archived,
        )
        if result.is_err():
            return Err(result.unwrap_err())

        return Ok(ListConversationsOutput(conversations=result.unwrap()))
