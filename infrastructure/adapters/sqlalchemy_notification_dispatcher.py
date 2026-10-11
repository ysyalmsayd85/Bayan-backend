"""SQLAlchemy adapter for NotificationDispatchPort.

SAAS TRANSFORMATION — Phase 1, S8
─────────────────────────────────
Replaces the asyncpg-based ``OutboxNotificationDispatcher``.  Writes
notification intents to the ``notification_outbox`` table via SQLAlchemy
ORM.
"""

from __future__ import annotations

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from application.ports.external.notification_dispatch_port import NotificationDispatchPort
from application.use_cases.notify_user_use_case import NotificationIntent
from infrastructure.database.orm_models import NotificationOutboxModel
from shared.errors import AppError
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


class SqlalchemyNotificationDispatcher(NotificationDispatchPort):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def dispatch(self, intents: list[NotificationIntent]) -> Result[int, AppError]:
        if not intents:
            return Ok(0)

        inserted = 0
        try:
            async with self._session_factory() as session:
                for intent in intents:
                    existing = await session.execute(
                        select(NotificationOutboxModel).where(
                            NotificationOutboxModel.user_id == int(intent.user_id),
                            NotificationOutboxModel.book_id == int(intent.book_id),
                            NotificationOutboxModel.status == "pending",
                        )
                    )
                    if existing.scalar_one_or_none() is not None:
                        continue

                    session.add(
                        NotificationOutboxModel(
                            id=uuid.uuid4().hex,
                            user_id=int(intent.user_id),
                            book_id=int(intent.book_id),
                            title=intent.title or "",
                            author=intent.author or "",
                            file_url=intent.file_url,
                            legacy_file_id=intent.legacy_file_id,
                            requested_lang=intent.requested_lang or "ar",
                            found_lang=intent.found_lang or "ar",
                            status="pending",
                            tenant_id=intent.tenant_id or "00000000000000000000000000000000",
                        )
                    )
                    inserted += 1
                await session.commit()
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error(
                "[NotificationDispatcher] Error writing %d intent(s): %s",
                len(intents),
                exc,
                exc_info=True,
            )
            return Err(AppError.UNAVAILABLE)

        skipped = len(intents) - inserted
        logger.info(
            "[NotificationDispatcher] enqueued %d intent(s) to outbox (%d skipped as duplicates).",
            inserted,
            skipped,
        )
        return Ok(inserted)
