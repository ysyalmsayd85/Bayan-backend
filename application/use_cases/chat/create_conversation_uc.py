from __future__ import annotations

from application.dto.chat_dto import (
    CreateConversationInput,
    CreateConversationOutput,
)
from application.ports.repositories.conversation_repo import ConversationRepo
from shared.errors import AppError
from shared.result import Err, Ok, Result


class CreateConversationUseCase:
    def __init__(self, conversation_repo: ConversationRepo) -> None:
        self._conversation_repo = conversation_repo

    async def __call__(
        self,
        input_dto: CreateConversationInput,
    ) -> Result[CreateConversationOutput, AppError]:
        result = await self._conversation_repo.create(
            user_id=input_dto.user_id,
            title=input_dto.title,
        )
        if result.is_err():
            return Err(result.unwrap_err())

        return Ok(CreateConversationOutput(conversation=result.unwrap()))
