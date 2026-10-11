from __future__ import annotations

import logging

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from application.ports.repositories.billing_event_repo import BillingEventRepo
from domain.entities.billing_event import BillingEvent
from infrastructure.database.billing_models import BillingEventModel
from shared.errors import AppError
from shared.ids import TenantId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


def _to_entity(model: BillingEventModel) -> BillingEvent:
    return BillingEvent(
        id=model.id,
        tenant_id=TenantId(model.tenant_id),
        provider=model.provider,
        provider_event_id=model.provider_event_id,
        event_type=model.event_type,
        tier=model.tier,
        amount_cents=model.amount_cents,
        currency=model.currency,
        status=model.status,
        raw=model.raw,
        created_at=model.created_at,
    )


class SqlalchemyBillingEventRepo(BillingEventRepo):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def record(self, event: BillingEvent) -> Result[bool, AppError]:
        try:
            async with self._session_factory() as session:
                model = BillingEventModel(
                    id=event.id,
                    tenant_id=str(event.tenant_id),
                    provider=event.provider,
                    provider_event_id=event.provider_event_id,
                    event_type=event.event_type,
                    tier=event.tier,
                    amount_cents=event.amount_cents,
                    currency=event.currency,
                    status=event.status,
                    raw=event.raw,
                )
                session.add(model)
                await session.commit()
            return Ok(True)
        except IntegrityError:
            # Duplicate (provider, provider_event_id) — already processed.
            return Ok(False)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[BillingEventRepo.record] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def exists(self, provider: str, provider_event_id: str) -> Result[bool, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(BillingEventModel.id).where(
                    BillingEventModel.provider == provider,
                    BillingEventModel.provider_event_id == provider_event_id,
                )
                result = await session.execute(stmt)
                row = result.scalar_one_or_none()
            return Ok(row is not None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[BillingEventRepo.exists] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def list_for_tenant(
        self,
        tenant_id: TenantId,
        limit: int = 50,
        offset: int = 0,
    ) -> Result[list[BillingEvent], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(BillingEventModel)
                    .where(BillingEventModel.tenant_id == str(tenant_id))
                    .order_by(BillingEventModel.created_at.desc())
                    .offset(offset)
                    .limit(limit)
                )
                result = await session.execute(stmt)
                rows = result.scalars().all()
            return Ok([_to_entity(r) for r in rows])
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[BillingEventRepo.list_for_tenant] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def count_for_tenant(self, tenant_id: TenantId) -> Result[int, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(func.count())
                    .select_from(BillingEventModel)
                    .where(BillingEventModel.tenant_id == str(tenant_id))
                )
                total = (await session.execute(stmt)).scalar_one()
            return Ok(total)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[BillingEventRepo.count_for_tenant] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)
