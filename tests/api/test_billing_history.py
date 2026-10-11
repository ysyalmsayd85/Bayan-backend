"""Stage 2.7 — billing history.

Repository + use case tests against in-memory SQLite (raw column remapped
to a portable JSON type so the ORM works without Postgres).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa
from sqlalchemy import Column, String, Table
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from application.use_cases.billing.get_billing_history_uc import (
    GetBillingHistoryInput,
    GetBillingHistoryUseCase,
)
from domain.entities.billing_event import BillingEvent
from infrastructure.adapters.sqlalchemy_billing_event_repo import SqlalchemyBillingEventRepo
from infrastructure.database.billing_models import BillingEventModel
from shared.ids import TenantId

pytestmark = pytest.mark.asyncio

_META = BillingEventModel.metadata


def _ensure_fk_targets() -> None:
    if "tenants" not in _META.tables:
        Table("tenants", _META, Column("id", String(36), primary_key=True))


@pytest.fixture
async def repo():
    _ensure_fk_targets()
    BillingEventModel.__table__.c.raw.type = sa.JSON()
    engine = create_async_engine("sqlite+aiosqlite://")
    # SQLite does not enforce FKs; skip the real "tenants" model which is
    # Postgres-only (JSONB) and would fail to compile in a full-suite run.
    tables = [_META.tables["billing_events"]]
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: _META.create_all(c, tables=tables, checkfirst=True))
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    yield SqlalchemyBillingEventRepo(session_factory=factory)
    await engine.dispose()


def _make_event(
    tenant_id: TenantId, provider_event_id: str, created_at, event_type: str = "invoice.paid"
) -> BillingEvent:
    return BillingEvent(
        id=provider_event_id,
        tenant_id=tenant_id,
        provider="stripe",
        provider_event_id=provider_event_id,
        event_type=event_type,
        tier="PRO",
        amount_cents=2900,
        currency="usd",
        status="processed",
        created_at=created_at,
    )


async def test_record_then_history(repo: SqlalchemyBillingEventRepo) -> None:
    tenant = TenantId("tenant-1")
    base = datetime(2026, 9, 1, tzinfo=UTC)
    for i in range(3):
        ok = (await repo.record(_make_event(tenant, f"evt-{i}", base + timedelta(hours=i)))).unwrap()
        assert ok is True

    events = (await repo.list_for_tenant(tenant)).unwrap()
    assert [e.provider_event_id for e in events] == ["evt-2", "evt-1", "evt-0"]
    assert (await repo.count_for_tenant(tenant)).unwrap() == 3

    page = (await repo.list_for_tenant(tenant, limit=1, offset=1)).unwrap()
    assert [e.provider_event_id for e in page] == ["evt-1"]


async def test_tenant_isolation(repo: SqlalchemyBillingEventRepo) -> None:
    t1 = TenantId("t-1")
    t2 = TenantId("t-2")
    await repo.record(_make_event(t1, "a", datetime(2026, 9, 1, tzinfo=UTC)))
    await repo.record(_make_event(t2, "b", datetime(2026, 9, 1, tzinfo=UTC)))

    assert (await repo.count_for_tenant(t1)).unwrap() == 1
    assert len((await repo.list_for_tenant(t2)).unwrap()) == 1


async def test_use_case_pagination(repo: SqlalchemyBillingEventRepo) -> None:
    tenant = TenantId("tenant-1")
    base = datetime(2026, 9, 1, tzinfo=UTC)
    for i in range(5):
        await repo.record(_make_event(tenant, f"evt-{i}", base + timedelta(hours=i)))

    uc = GetBillingHistoryUseCase(repo)
    out = (await uc(GetBillingHistoryInput(tenant_id=tenant, page=2, page_size=2))).unwrap()
    assert out.total == 5
    assert [e.provider_event_id for e in out.events] == ["evt-2", "evt-1"]
    assert out.events[0].amount_cents == 2900
    assert out.events[0].created_at  # isoformat serialised
