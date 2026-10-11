"""Use Case: React to a chat message (like/dislike/bookmark).

application/use_cases/chat/react_to_message_uc.py
──────────────────────────────────────────────────
Upserts the reaction for the current user on an owned message and returns
the updated state (current user's like/dislike, bookmark flag, counts).
"""

from __future__ import annotations

from application.dto.chat_dto import MessageReactionState, ReactToMessageInput
from application.ports.repositories.chat_repo import ChatRepo
from shared.errors import AppError
from shared.result import Err, Result

VALID_REACTION_TYPES: frozenset[str] = frozenset({"like", "dislike", "bookmark"})


class ReactToMessageUseCase:
    def __init__(self, chat_repo: ChatRepo) -> None:
        self._chat_repo = chat_repo

    async def __call__(self, input_dto: ReactToMessageInput) -> Result[MessageReactionState, AppError]:
        if input_dto.reaction_type not in VALID_REACTION_TYPES:
            return Err(AppError.INVALID_INPUT)
        return await self._chat_repo.set_reaction(
            user_id=input_dto.user_id,
            message_id=input_dto.message_id,
            reaction_type=input_dto.reaction_type,
        )
