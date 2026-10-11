from __future__ import annotations

from application.dto.chat_dto import (
    GetChatHistoryInput,
    GetChatHistoryOutput,
)
from application.ports.repositories.chat_repo import ChatRepo
from shared.errors import AppError
from shared.result import Err, Ok, Result


class GetChatHistoryUseCase:
    def __init__(self, chat_repo: ChatRepo) -> None:
        self._chat_repo = chat_repo

    async def __call__(
        self,
        input_dto: GetChatHistoryInput,
    ) -> Result[GetChatHistoryOutput, AppError]:
        limit = min(input_dto.page_size, 100)
        offset = (input_dto.page - 1) * limit

        total_result = await self._chat_repo.count_by_user(
            input_dto.user_id,
            conversation_id=input_dto.conversation_id,
        )
        if total_result.is_err():
            return Err(total_result.unwrap_err())

        history_result = await self._chat_repo.get_history(
            user_id=input_dto.user_id,
            limit=limit,
            offset=offset,
            conversation_id=input_dto.conversation_id,
        )
        if history_result.is_err():
            return Err(history_result.unwrap_err())

        return Ok(
            GetChatHistoryOutput(
                messages=history_result.unwrap(),
                total=total_result.unwrap(),
            )
        )
