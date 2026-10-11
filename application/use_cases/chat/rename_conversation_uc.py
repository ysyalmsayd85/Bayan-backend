from __future__ import annotations

from application.dto.chat_dto import (
    RenameConversationInput,
    RenameConversationOutput,
)
from application.ports.repositories.conversation_repo import ConversationRepo
from shared.errors import AppError
from shared.result import Err, Ok, Result


class RenameConversationUseCase:
    def __init__(self, conversation_repo: ConversationRepo) -> None:
        self._conversation_repo = conversation_repo

    async def __call__(
        self,
        input_dto: RenameConversationInput,
    ) -> Result[RenameConversationOutput, AppError]:
        conv_result = await self._conversation_repo.get_by_id(input_dto.conversation_id)
        if conv_result.is_err():
            return Err(conv_result.unwrap_err())

        conv = conv_result.unwrap()
        if conv is None:
            return Err(AppError.NOT_FOUND)
        if conv.user_id != input_dto.user_id:
            return Err(AppError.FORBIDDEN)

        update_result = await self._conversation_repo.update_title(
            conversation_id=input_dto.conversation_id,
            title=input_dto.title,
        )
        if update_result.is_err():
            return Err(update_result.unwrap_err())

        return Ok(RenameConversationOutput(conversation=update_result.unwrap()))
