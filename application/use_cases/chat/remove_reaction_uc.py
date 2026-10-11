"""Use Case: Remove a chat message reaction/bookmark.

application/use_cases/chat/remove_reaction_uc.py
────────────────────────────────────────────────────
Deletes the reaction for the current user and returns the updated state.
"""

from __future__ import annotations

from application.dto.chat_dto import MessageReactionState, RemoveReactionInput
from application.ports.repositories.chat_repo import ChatRepo
from shared.errors import AppError
from shared.result import Err, Result


class RemoveReactionUseCase:
    def __init__(self, chat_repo: ChatRepo) -> None:
        self._chat_repo = chat_repo

    async def __call__(self, input_dto: RemoveReactionInput) -> Result[MessageReactionState, AppError]:
        if input_dto.reaction_type not in {"like", "dislike", "bookmark"}:
            return Err(AppError.INVALID_INPUT)
        return await self._chat_repo.delete_reaction(
            user_id=input_dto.user_id,
            message_id=input_dto.message_id,
            reaction_type=input_dto.reaction_type,
        )
