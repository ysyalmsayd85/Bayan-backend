"""Outbound Port — Conversation Repository.

application/ports/repositories/conversation_repo.py
──────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from application.dto.chat_dto import ConversationDTO
from shared.errors import AppError
from shared.ids import ConversationId, UserId
from shared.result import Result


@runtime_checkable
class ConversationRepo(Protocol):
    async def create(
        self,
        user_id: UserId,
        title: str = "New conversation",
    ) -> Result[ConversationDTO, AppError]: ...

    async def get_by_id(
        self,
        conversation_id: ConversationId,
    ) -> Result[ConversationDTO | None, AppError]: ...

    async def list_for_user(
        self,
        user_id: UserId,
        include_archived: bool = False,
    ) -> Result[list[ConversationDTO], AppError]: ...

    async def update_title(
        self,
        conversation_id: ConversationId,
        title: str,
    ) -> Result[ConversationDTO, AppError]: ...

    async def toggle_pin(
        self,
        conversation_id: ConversationId,
    ) -> Result[ConversationDTO, AppError]: ...

    async def toggle_archive(
        self,
        conversation_id: ConversationId,
    ) -> Result[ConversationDTO, AppError]: ...

    async def delete(
        self,
        conversation_id: ConversationId,
    ) -> Result[int, AppError]: ...

    async def get_message_count(
        self,
        conversation_id: ConversationId,
    ) -> Result[int, AppError]: ...
