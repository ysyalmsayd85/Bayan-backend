from __future__ import annotations

import logging

from application.dto.chat_dto import (
    SendChatMessageInput,
    SendChatMessageOutput,
)
from application.ports.repositories.chat_repo import ChatRepo
from application.ports.repositories.conversation_repo import ConversationRepo
from application.use_cases.chat_use_case import ChatInput, ChatUseCase
from shared.errors import AppError
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


class SendChatMessageUseCase:
    def __init__(
        self,
        chat_use_case: ChatUseCase,
        chat_repo: ChatRepo,
        conversation_repo: ConversationRepo,
    ) -> None:
        self._chat_use_case = chat_use_case
        self._chat_repo = chat_repo
        self._conversation_repo = conversation_repo

    async def __call__(
        self,
        input_dto: SendChatMessageInput,
    ) -> Result[SendChatMessageOutput, AppError]:
        message = (input_dto.message or "").strip()
        if not message:
            return Err(AppError.INVALID_INPUT)

        conversation_id = input_dto.conversation_id
        if conversation_id is None:
            conv_result = await self._conversation_repo.create(user_id=input_dto.user_id)
            if conv_result.is_err():
                return Err(conv_result.unwrap_err())
            conversation_id = conv_result.unwrap().id

        user_msg_result = await self._chat_repo.add_message(
            user_id=input_dto.user_id,
            role="user",
            content=message,
            conversation_id=conversation_id,
        )
        if user_msg_result.is_err():
            return Err(user_msg_result.unwrap_err())

        llm_result = await self._chat_use_case(
            ChatInput(
                user_id=input_dto.user_id,
                message=message,
                user_profile=None,
                history_summary=None,
                history=input_dto.history or None,
            )
        )
        if llm_result.is_err():
            return Err(llm_result.unwrap_err())

        reply = llm_result.unwrap().reply
        route = llm_result.unwrap().route

        assistant_msg_result = await self._chat_repo.add_message(
            user_id=input_dto.user_id,
            role="assistant",
            content=reply,
            conversation_id=conversation_id,
        )
        if assistant_msg_result.is_err():
            return Err(assistant_msg_result.unwrap_err())

        retention_result = await self._chat_repo.enforce_retention(
            user_id=input_dto.user_id,
            max_messages=100,
            conversation_id=conversation_id,
        )
        if retention_result.is_err():
            logger.warning(
                "[SendChatMessageUseCase] retention enforcement failed: %s",
                retention_result.unwrap_err(),
            )

        return Ok(SendChatMessageOutput(reply=reply, route=route, conversation_id=conversation_id))
