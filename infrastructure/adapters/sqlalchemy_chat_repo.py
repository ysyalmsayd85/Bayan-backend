from __future__ import annotations

import logging
import uuid

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from application.dto.chat_dto import ChatMessageDTO, MessageReactionState
from application.ports.repositories.chat_repo import ChatRepo
from infrastructure.database.chat_models import ChatMessageModel, ChatMessageReactionModel
from shared.errors import AppError
from shared.ids import ConversationId, UserId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


_REACTION_TYPES: frozenset[str] = frozenset({"like", "dislike", "bookmark"})
_REACTION_SIBLINGS: dict[str, str | None] = {"like": "dislike", "dislike": "like", "bookmark": None}


def _build_reaction_state(
    message_id: str,
    user_id: str,
    rows: list,
) -> MessageReactionState:
    """Collapse reaction rows into the per-message state for *user_id*."""
    reaction: str | None = None
    bookmarked = False
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.reaction_type] = counts.get(row.reaction_type, 0) + 1
        if row.user_id == user_id:
            if row.reaction_type in ("like", "dislike"):
                reaction = row.reaction_type
            elif row.reaction_type == "bookmark":
                bookmarked = True
    return MessageReactionState(
        message_id=message_id,
        reaction=reaction,
        bookmarked=bookmarked,
        counts=counts,
    )


class SqlalchemyChatRepo(ChatRepo):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def add_message(
        self,
        user_id: UserId,
        role: str,
        content: str,
        conversation_id: ConversationId | None = None,
    ) -> Result[ChatMessageDTO, AppError]:
        try:
            async with self._session_factory() as session:
                model = ChatMessageModel(
                    id=str(uuid.uuid4()),
                    user_id=str(user_id),
                    conversation_id=str(conversation_id) if conversation_id else None,
                    role=role,
                    content=content,
                )
                session.add(model)
                await session.commit()
                await session.refresh(model)
            return Ok(
                ChatMessageDTO(
                    id=model.id,
                    user_id=UserId(model.user_id),
                    conversation_id=ConversationId(model.conversation_id) if model.conversation_id else None,
                    role=model.role,
                    content=model.content,
                    created_at=model.created_at,
                )
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyChatRepo.add_message] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_history(
        self,
        user_id: UserId,
        limit: int = 50,
        offset: int = 0,
        conversation_id: ConversationId | None = None,
    ) -> Result[list[ChatMessageDTO], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(ChatMessageModel).where(
                    ChatMessageModel.user_id == str(user_id),
                    ChatMessageModel.deleted == False,  # noqa: E712
                )
                if conversation_id:
                    stmt = stmt.where(ChatMessageModel.conversation_id == str(conversation_id))
                stmt = stmt.order_by(ChatMessageModel.created_at.asc()).offset(offset).limit(limit)
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok(
                [
                    ChatMessageDTO(
                        id=m.id,
                        user_id=UserId(m.user_id),
                        conversation_id=ConversationId(m.conversation_id) if m.conversation_id else None,
                        role=m.role,
                        content=m.content,
                        created_at=m.created_at,
                    )
                    for m in models
                ]
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyChatRepo.get_history] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def count_by_user(
        self,
        user_id: UserId,
        conversation_id: ConversationId | None = None,
    ) -> Result[int, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(func.count())
                    .select_from(ChatMessageModel)
                    .where(
                        ChatMessageModel.user_id == str(user_id),
                        ChatMessageModel.deleted == False,  # noqa: E712
                    )
                )
                if conversation_id:
                    stmt = stmt.where(ChatMessageModel.conversation_id == str(conversation_id))
                result = await session.execute(stmt)
                total = result.scalar_one()
            return Ok(total)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyChatRepo.count_by_user] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def delete_by_user(
        self,
        user_id: UserId,
        conversation_id: ConversationId | None = None,
    ) -> Result[int, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = delete(ChatMessageModel).where(
                    ChatMessageModel.user_id == str(user_id),
                )
                if conversation_id:
                    stmt = stmt.where(ChatMessageModel.conversation_id == str(conversation_id))
                result = await session.execute(stmt)
                deleted = result.rowcount
                await session.commit()
            return Ok(deleted)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyChatRepo.delete_by_user] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def enforce_retention(
        self,
        user_id: UserId,
        max_messages: int = 100,
        conversation_id: ConversationId | None = None,
    ) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                where_clause = [ChatMessageModel.user_id == str(user_id)]
                if conversation_id:
                    where_clause.append(ChatMessageModel.conversation_id == str(conversation_id))
                count_stmt = select(func.count()).select_from(ChatMessageModel).where(*where_clause)
                total = (await session.execute(count_stmt)).scalar_one()
                if total > max_messages:
                    subq = (
                        select(ChatMessageModel.id)
                        .where(*where_clause)
                        .order_by(ChatMessageModel.created_at.desc())
                        .offset(max_messages)
                    )
                    delete_stmt = delete(ChatMessageModel).where(
                        ChatMessageModel.id.in_(subq),
                    )
                    await session.execute(delete_stmt)
                    await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyChatRepo.enforce_retention] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_by_id(
        self,
        message_id: str,
        user_id: UserId,
    ) -> Result[ChatMessageDTO | None, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(ChatMessageModel).where(
                    ChatMessageModel.id == message_id,
                    ChatMessageModel.user_id == str(user_id),
                    ChatMessageModel.deleted == False,  # noqa: E712
                )
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
            if model is None:
                return Ok(None)
            return Ok(
                ChatMessageDTO(
                    id=model.id,
                    user_id=UserId(model.user_id),
                    conversation_id=ConversationId(model.conversation_id) if model.conversation_id else None,
                    role=model.role,
                    content=model.content,
                    created_at=model.created_at,
                )
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyChatRepo.get_by_id] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def update_user_message(
        self,
        message_id: str,
        user_id: UserId,
        content: str,
    ) -> Result[ChatMessageDTO | None, AppError]:
        try:
            from datetime import UTC, datetime

            async with self._session_factory() as session:
                stmt = select(ChatMessageModel).where(
                    ChatMessageModel.id == message_id,
                    ChatMessageModel.user_id == str(user_id),
                    ChatMessageModel.role == "user",
                    ChatMessageModel.deleted == False,  # noqa: E712
                )
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
                if model is None:
                    return Ok(None)
                model.content = content
                model.updated_at = datetime.now(tz=UTC)
                await session.commit()
                await session.refresh(model)
            return Ok(
                ChatMessageDTO(
                    id=model.id,
                    user_id=UserId(model.user_id),
                    conversation_id=ConversationId(model.conversation_id) if model.conversation_id else None,
                    role=model.role,
                    content=model.content,
                    created_at=model.created_at,
                )
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyChatRepo.update_user_message] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def update_assistant_message(
        self,
        message_id: str,
        user_id: UserId,
        content: str,
    ) -> Result[ChatMessageDTO | None, AppError]:
        try:
            from datetime import UTC, datetime

            async with self._session_factory() as session:
                stmt = select(ChatMessageModel).where(
                    ChatMessageModel.id == message_id,
                    ChatMessageModel.user_id == str(user_id),
                    ChatMessageModel.role == "assistant",
                    ChatMessageModel.deleted == False,  # noqa: E712
                )
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
                if model is None:
                    return Ok(None)
                model.content = content
                model.updated_at = datetime.now(tz=UTC)
                await session.commit()
                await session.refresh(model)
            return Ok(
                ChatMessageDTO(
                    id=model.id,
                    user_id=UserId(model.user_id),
                    conversation_id=ConversationId(model.conversation_id) if model.conversation_id else None,
                    role=model.role,
                    content=model.content,
                    created_at=model.created_at,
                )
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyChatRepo.update_assistant_message] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def delete_message(
        self,
        message_id: str,
        user_id: UserId,
    ) -> Result[int, AppError]:
        """Soft-delete an owned message (Stage 2.6).

        Sets ``content`` to NULL and ``deleted`` to true so the surrounding
        conversation context survives regeneration while the message no
        longer appears in history. Ownership is enforced by the WHERE clause.
        """
        try:
            from datetime import UTC, datetime

            async with self._session_factory() as session:
                stmt = (
                    update(ChatMessageModel)
                    .where(
                        ChatMessageModel.id == message_id,
                        ChatMessageModel.user_id == str(user_id),
                        ChatMessageModel.deleted == False,  # noqa: E712
                    )
                    .values(content=None, deleted=True, updated_at=datetime.now(tz=UTC))
                )
                result = await session.execute(stmt)
                deleted = result.rowcount
                await session.commit()
            return Ok(deleted)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyChatRepo.delete_message] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    # ── Reactions & bookmarks (Stage 2.5) ──────────────────────────────────

    async def set_reaction(
        self,
        user_id: UserId,
        message_id: str,
        reaction_type: str,
    ) -> Result[MessageReactionState, AppError]:
        if reaction_type not in _REACTION_TYPES:
            return Err(AppError.INVALID_INPUT)
        try:
            async with self._session_factory() as session:
                msg = (
                    await session.execute(
                        select(ChatMessageModel).where(
                            ChatMessageModel.id == message_id,
                            ChatMessageModel.user_id == str(user_id),
                            ChatMessageModel.deleted == False,  # noqa: E712
                        )
                    )
                ).scalar_one_or_none()
                if msg is None:
                    return Err(AppError.NOT_FOUND)

                sibling = _REACTION_SIBLINGS.get(reaction_type)
                if sibling:
                    await session.execute(
                        delete(ChatMessageReactionModel).where(
                            ChatMessageReactionModel.message_id == message_id,
                            ChatMessageReactionModel.user_id == str(user_id),
                            ChatMessageReactionModel.reaction_type == sibling,
                        )
                    )

                row = (
                    await session.execute(
                        select(ChatMessageReactionModel).where(
                            ChatMessageReactionModel.message_id == message_id,
                            ChatMessageReactionModel.user_id == str(user_id),
                            ChatMessageReactionModel.reaction_type == reaction_type,
                        )
                    )
                ).scalar_one_or_none()
                if row is None:
                    session.add(
                        ChatMessageReactionModel(
                            message_id=message_id,
                            user_id=str(user_id),
                            reaction_type=reaction_type,
                        )
                    )
                await session.commit()
            return await self.get_reaction_state(user_id, message_id)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyChatRepo.set_reaction] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def delete_reaction(
        self,
        user_id: UserId,
        message_id: str,
        reaction_type: str,
    ) -> Result[MessageReactionState, AppError]:
        if reaction_type not in _REACTION_TYPES:
            return Err(AppError.INVALID_INPUT)
        try:
            async with self._session_factory() as session:
                await session.execute(
                    delete(ChatMessageReactionModel).where(
                        ChatMessageReactionModel.message_id == message_id,
                        ChatMessageReactionModel.user_id == str(user_id),
                        ChatMessageReactionModel.reaction_type == reaction_type,
                    )
                )
                await session.commit()
            return await self.get_reaction_state(user_id, message_id)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyChatRepo.delete_reaction] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_reaction_state(
        self,
        user_id: UserId,
        message_id: str,
    ) -> Result[MessageReactionState, AppError]:
        try:
            async with self._session_factory() as session:
                rows = (
                    (
                        await session.execute(
                            select(ChatMessageReactionModel).where(
                                ChatMessageReactionModel.message_id == message_id,
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
            return Ok(_build_reaction_state(message_id, str(user_id), rows))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyChatRepo.get_reaction_state] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_reactions_for_messages(
        self,
        user_id: UserId,
        message_ids: list[str],
    ) -> Result[dict[str, MessageReactionState], AppError]:
        if not message_ids:
            return Ok({})
        try:
            async with self._session_factory() as session:
                rows = (
                    (
                        await session.execute(
                            select(ChatMessageReactionModel).where(ChatMessageReactionModel.message_id.in_(message_ids))
                        )
                    )
                    .scalars()
                    .all()
                )
            states: dict[str, MessageReactionState] = {}
            for message_id in message_ids:
                states[message_id] = _build_reaction_state(
                    message_id,
                    str(user_id),
                    [r for r in rows if r.message_id == message_id],
                )
            return Ok(states)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyChatRepo.get_reactions_for_messages] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)
