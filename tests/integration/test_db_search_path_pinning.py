"""Integration test: the DB engine re-pins ``search_path`` every transaction.

Reproduces the Railway/Neon failure mode where the session ``search_path`` is
lost (e.g. under PgBouncer transaction pooling) and verifies the engine's
``begin`` hook restores the default schema so unqualified statements resolve.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

pytestmark = pytest.mark.integration


async def test_engine_repins_search_path_after_transaction(
    session_factory: async_sessionmaker | None,
) -> None:
    if session_factory is None:
        pytest.skip("Postgres/SQLAlchemy unavailable")

    async with session_factory() as session:
        # Simulate a pooled connection that lost search_path.
        await session.execute(text("SET search_path TO ''"))
        await session.commit()

        # Next transaction begins -> engine hook must re-pin the default schema.
        current_schema = (await session.execute(text("SELECT current_schema()"))).scalar()

    assert current_schema is not None, "engine failed to re-pin search_path per transaction"


async def test_migrations_create_required_tables(
    session_factory: async_sessionmaker | None,
) -> None:
    """A clean-DB ``alembic upgrade head`` creates the version + core tables."""
    if session_factory is None:
        pytest.skip("Postgres/SQLAlchemy unavailable")

    async with session_factory() as session:
        tables = set(
            (
                await session.execute(
                    text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")
                )
            )
            .scalars()
            .all()
        )
        version = (await session.execute(text("SELECT version_num FROM public.alembic_version"))).scalar()

    assert version, "alembic_version is empty after migrations"
    for required in ("alembic_version", "users", "books"):
        assert required in tables, f"migration chain did not create {required!r}"
