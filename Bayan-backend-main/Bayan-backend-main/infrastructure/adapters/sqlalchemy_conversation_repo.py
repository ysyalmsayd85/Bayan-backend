from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from application.dto.chat_dto import ConversationDTO
from application.ports.repositories.conversation_repo import ConversationRepo
from infrastructure.database.chat_models import ChatMessageModel, ConversationModel
from shared.errors import AppError
from shared.ids import ConversationId, UserId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


class SqlalchemyConversationRepo(ConversationRepo):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def create(
        self,
        user_id: UserId,
        title: str = "New conversation",
    ) -> Result[ConversationDTO, AppError]:
        try:
            async with self._session_factory() as session:
                model = ConversationModel(
                    id=str(uuid.uuid4()),
                    user_id=str(user_id),
                    title=title,
                )
                session.add(model)
                await session.commit()
                await session.refresh(model)
            return Ok(
                ConversationDTO(
                    id=ConversationId(model.id),
                    user_id=UserId(model.user_id),
                    title=model.title,
                    is_pinned=model.is_pinned,
                    is_archived=model.is_archived,
                    created_at=model.created_at,
                    updated_at=model.updated_at,
                )
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyConversationRepo.create] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_by_id(
        self,
        conversation_id: ConversationId,
    ) -> Result[ConversationDTO | None, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(ConversationModel).where(
                    ConversationModel.id == str(conversation_id),
                )
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
            if model is None:
                return Ok(None)
            return Ok(
                ConversationDTO(
                    id=ConversationId(model.id),
                    user_id=UserId(model.user_id),
                    title=model.title,
                    is_pinned=model.is_pinned,
                    is_archived=model.is_archived,
                    created_at=model.created_at,
                    updated_at=model.updated_at,
                )
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyConversationRepo.get_by_id] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def list_for_user(
        self,
        user_id: UserId,
        include_archived: bool = False,
    ) -> Result[list[ConversationDTO], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(ConversationModel).where(ConversationModel.user_id == str(user_id))
                if not include_archived:
                    stmt = stmt.where(ConversationModel.is_archived.is_(False))
                stmt = stmt.order_by(ConversationModel.updated_at.desc())
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok(
                [
                    ConversationDTO(
                        id=ConversationId(m.id),
                        user_id=UserId(m.user_id),
                        title=m.title,
                        is_pinned=m.is_pinned,
                        is_archived=m.is_archived,
                        created_at=m.created_at,
                        updated_at=m.updated_at,
                    )
                    for m in models
                ]
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyConversationRepo.list_for_user] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def update_title(
        self,
        conversation_id: ConversationId,
        title: str,
    ) -> Result[ConversationDTO, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    update(ConversationModel)
                    .where(ConversationModel.id == str(conversation_id))
                    .values(title=title, updated_at=datetime.now(UTC))
                    .returning(ConversationModel)
                )
                result = await session.execute(stmt)
                model = result.scalar_one()
                await session.commit()
            return Ok(
                ConversationDTO(
                    id=ConversationId(model.id),
                    user_id=UserId(model.user_id),
                    title=model.title,
                    is_pinned=model.is_pinned,
                    is_archived=model.is_archived,
                    created_at=model.created_at,
                    updated_at=model.updated_at,
                )
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyConversationRepo.update_title] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def toggle_pin(
        self,
        conversation_id: ConversationId,
    ) -> Result[ConversationDTO, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    update(ConversationModel)
                    .where(ConversationModel.id == str(conversation_id))
                    .values(
                        is_pinned=~ConversationModel.is_pinned,
                        updated_at=datetime.now(UTC),
                    )
                    .returning(ConversationModel)
                )
                result = await session.execute(stmt)
                model = result.scalar_one()
                await session.commit()
            return Ok(
                ConversationDTO(
                    id=ConversationId(model.id),
                    user_id=UserId(model.user_id),
                    title=model.title,
                    is_pinned=model.is_pinned,
                    is_archived=model.is_archived,
                    created_at=model.created_at,
                    updated_at=model.updated_at,
                )
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyConversationRepo.toggle_pin] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def toggle_archive(
        self,
        conversation_id: ConversationId,
    ) -> Result[ConversationDTO, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    update(ConversationModel)
                    .where(ConversationModel.id == str(conversation_id))
                    .values(
                        is_archived=~ConversationModel.is_archived,
                        updated_at=datetime.now(UTC),
                    )
                    .returning(ConversationModel)
                )
                result = await session.execute(stmt)
                model = result.scalar_one()
                await session.commit()
            return Ok(
                ConversationDTO(
                    id=ConversationId(model.id),
                    user_id=UserId(model.user_id),
                    title=model.title,
                    is_pinned=model.is_pinned,
                    is_archived=model.is_archived,
                    created_at=model.created_at,
                    updated_at=model.updated_at,
                )
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyConversationRepo.toggle_archive] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def delete(
        self,
        conversation_id: ConversationId,
    ) -> Result[int, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = delete(ConversationModel).where(
                    ConversationModel.id == str(conversation_id),
                )
                result = await session.execute(stmt)
                deleted = result.rowcount
                await session.commit()
            return Ok(deleted)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyConversationRepo.delete] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_message_count(
        self,
        conversation_id: ConversationId,
    ) -> Result[int, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(func.count())
                    .select_from(ChatMessageModel)
                    .where(
                        ChatMessageModel.conversation_id == str(conversation_id),
                    )
                )
                result = await session.execute(stmt)
                total = result.scalar_one()
            return Ok(total)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyConversationRepo.get_message_count] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)
