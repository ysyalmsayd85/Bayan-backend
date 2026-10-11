from __future__ import annotations

from typing import Protocol, runtime_checkable

from application.dto.chat_dto import ChatMessageDTO, MessageReactionState
from shared.errors import AppError
from shared.ids import ConversationId, UserId
from shared.result import Result

__all__ = ["ChatRepo"]


@runtime_checkable
class ChatRepo(Protocol):
    async def add_message(
        self,
        user_id: UserId,
        role: str,
        content: str,
        conversation_id: ConversationId | None = None,
    ) -> Result[ChatMessageDTO, AppError]: ...

    async def get_history(
        self,
        user_id: UserId,
        limit: int = 50,
        offset: int = 0,
        conversation_id: ConversationId | None = None,
    ) -> Result[list[ChatMessageDTO], AppError]: ...

    async def count_by_user(
        self,
        user_id: UserId,
        conversation_id: ConversationId | None = None,
    ) -> Result[int, AppError]: ...

    async def delete_by_user(
        self,
        user_id: UserId,
        conversation_id: ConversationId | None = None,
    ) -> Result[int, AppError]: ...

    async def enforce_retention(
        self,
        user_id: UserId,
        max_messages: int = 100,
        conversation_id: ConversationId | None = None,
    ) -> Result[None, AppError]: ...

    async def get_by_id(
        self,
        message_id: str,
        user_id: UserId,
    ) -> Result[ChatMessageDTO | None, AppError]: ...

    async def update_user_message(
        self,
        message_id: str,
        user_id: UserId,
        content: str,
    ) -> Result[ChatMessageDTO | None, AppError]: ...

    async def update_assistant_message(
        self,
        message_id: str,
        user_id: UserId,
        content: str,
    ) -> Result[ChatMessageDTO | None, AppError]:
        """R24: overwrite a streamed assistant message's content in place.

        Used by the streaming use case to flush partial replies incrementally
        so a dropped connection does not lose the whole turn.
        """
        ...

    async def delete_message(
        self,
        message_id: str,
        user_id: UserId,
    ) -> Result[int, AppError]: ...

    async def set_reaction(
        self,
        user_id: UserId,
        message_id: str,
        reaction_type: str,
    ) -> Result[MessageReactionState, AppError]: ...

    async def delete_reaction(
        self,
        user_id: UserId,
        message_id: str,
        reaction_type: str,
    ) -> Result[MessageReactionState, AppError]: ...

    async def get_reaction_state(
        self,
        user_id: UserId,
        message_id: str,
    ) -> Result[MessageReactionState, AppError]: ...

    async def get_reactions_for_messages(
        self,
        user_id: UserId,
        message_ids: list[str],
    ) -> Result[dict[str, MessageReactionState], AppError]: ...
