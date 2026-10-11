from __future__ import annotations

from application.dto.chat_dto import (
    DeleteConversationInput,
    DeleteConversationOutput,
)
from application.ports.repositories.chat_repo import ChatRepo
from application.ports.repositories.conversation_repo import ConversationRepo
from shared.errors import AppError
from shared.result import Err, Ok, Result


class DeleteConversationUseCase:
    def __init__(
        self,
        conversation_repo: ConversationRepo,
        chat_repo: ChatRepo,
    ) -> None:
        self._conversation_repo = conversation_repo
        self._chat_repo = chat_repo

    async def __call__(
        self,
        input_dto: DeleteConversationInput,
    ) -> Result[DeleteConversationOutput, AppError]:
        conv_result = await self._conversation_repo.get_by_id(input_dto.conversation_id)
        if conv_result.is_err():
            return Err(conv_result.unwrap_err())

        conv = conv_result.unwrap()
        if conv is None:
            return Err(AppError.NOT_FOUND)
        if conv.user_id != input_dto.user_id:
            return Err(AppError.FORBIDDEN)

        delete_messages_result = await self._chat_repo.delete_by_user(
            user_id=input_dto.user_id,
            conversation_id=input_dto.conversation_id,
        )
        if delete_messages_result.is_err():
            return Err(delete_messages_result.unwrap_err())

        delete_conv_result = await self._conversation_repo.delete(
            conversation_id=input_dto.conversation_id,
        )
        if delete_conv_result.is_err():
            return Err(delete_conv_result.unwrap_err())

        return Ok(DeleteConversationOutput(deleted_count=delete_conv_result.unwrap()))
