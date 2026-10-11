"""Create all ORM tables and stamp Alembic head."""

from __future__ import annotations

import asyncio
import os

from infrastructure.env_helpers import to_async_dsn

_default_db = os.environ.get("DATABASE_URL", "")
if not _default_db:
    _default_db = "postgresql+asyncpg://postgres:postgres@localhost:5432/bayan"
    print("[WARN] DATABASE_URL not set — using localhost fallback")
_default_db = to_async_dsn(_default_db)
os.environ["DATABASE_URL"] = _default_db

from sqlalchemy.ext.asyncio import create_async_engine

import infrastructure.database.api_key_models
import infrastructure.database.auth_models
import infrastructure.database.book_models
import infrastructure.database.chat_models
import infrastructure.database.compliance_models
import infrastructure.database.gamification_models
import infrastructure.database.ingestion_models
import infrastructure.database.models
import infrastructure.database.notification_models
import infrastructure.database.orm_models
import infrastructure.database.push_models
import infrastructure.database.reader_models
import infrastructure.database.review_models
import infrastructure.database.tenant_models  # noqa: F401
from infrastructure.database.models import Base


async def main():
    db_url = os.environ["DATABASE_URL"]
    engine = create_async_engine(db_url, echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    print("All tables created.")
    await engine.dispose()

    from alembic.command import stamp
    from alembic.config import Config

    alembic_cfg = Config("alembic.ini")
    stamp(alembic_cfg, "head")
    print("Alembic stamped at head.")


asyncio.run(main())
