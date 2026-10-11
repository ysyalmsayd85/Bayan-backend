"""SQLAlchemy adapter for the PushSubscriptionRepo port.

application/ports/repositories/push_subscription_repo.py
───────────────────────────────────────────────────────────
Stores browser Web Push subscriptions in the ``push_subscriptions`` table.
``add`` is an idempotent upsert keyed on ``(user_id, endpoint)`` — a browser
re-subscribing with an identical endpoint must not create duplicates.
"""

from __future__ import annotations

import logging
import uuid
from typing import TYPE_CHECKING, cast

from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from application.ports.repositories.push_subscription_repo import PushSubscriptionRepo
from domain.entities.push_subscription import PushSubscription
from infrastructure.database.push_models import PushSubscriptionModel
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

if TYPE_CHECKING:
    from sqlalchemy.engine import CursorResult

logger = logging.getLogger(__name__)


class SqlalchemyPushSubscriptionRepo(PushSubscriptionRepo):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def add(self, subscription: PushSubscription) -> Result[PushSubscription, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(PushSubscriptionModel).where(
                    PushSubscriptionModel.user_id == str(subscription.user_id),
                    PushSubscriptionModel.endpoint == subscription.endpoint,
                )
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
                if model is None:
                    model = PushSubscriptionModel(
                        id=subscription.id or uuid.uuid4().hex,
                        user_id=str(subscription.user_id),
                        endpoint=subscription.endpoint,
                        p256dh=subscription.p256dh,
                        auth=subscription.auth,
                    )
                    session.add(model)
                else:
                    model.p256dh = subscription.p256dh
                    model.auth = subscription.auth
                await session.commit()
            return Ok(subscription)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[PushSubscriptionRepo.add] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def remove(self, user_id: UserId, endpoint: str) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = delete(PushSubscriptionModel).where(
                    PushSubscriptionModel.user_id == str(user_id),
                    PushSubscriptionModel.endpoint == endpoint,
                )
                result = cast("CursorResult", await session.execute(stmt))
                await session.commit()
                if result.rowcount == 0:
                    return Err(AppError.NOT_FOUND)
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[PushSubscriptionRepo.remove] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def remove_by_endpoint(self, endpoint: str) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                await session.execute(delete(PushSubscriptionModel).where(PushSubscriptionModel.endpoint == endpoint))
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[PushSubscriptionRepo.remove_by_endpoint] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def list_for_user(self, user_id: UserId) -> Result[list[PushSubscription], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(PushSubscriptionModel)
                    .where(PushSubscriptionModel.user_id == str(user_id))
                    .order_by(PushSubscriptionModel.created_at.desc())
                )
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok(
                [
                    PushSubscription(
                        id=m.id,
                        user_id=UserId(m.user_id),
                        endpoint=m.endpoint,
                        p256dh=m.p256dh,
                        auth=m.auth,
                        created_at=m.created_at,
                    )
                    for m in models
                ]
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[PushSubscriptionRepo.list_for_user] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)
