"""Alembic environment configuration — async SQLAlchemy.

BAYAN AUTH MIGRATION
────────────────────
All tables are managed by Alembic migrations under ``migrations/``.

Usage:
    alembic upgrade head    # apply pending migrations
    alembic downgrade -1    # rollback one revision
    alembic revision --autogenerate -m "description"
"""

from __future__ import annotations

import asyncio
import logging
import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

import infrastructure.database.api_key_models
import infrastructure.database.auth_models
import infrastructure.database.billing_models
import infrastructure.database.book_models
import infrastructure.database.chat_models
import infrastructure.database.compliance_models
import infrastructure.database.gamification_models
import infrastructure.database.ingestion_models
import infrastructure.database.notification_models
import infrastructure.database.orm_models
import infrastructure.database.push_models
import infrastructure.database.reader_models
import infrastructure.database.review_models
import infrastructure.database.tenant_models  # noqa: F401
from infrastructure.database.models import Base
from infrastructure.env_helpers import to_async_dsn

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# Allow DATABASE_URL env var to override alembic.ini sqlalchemy.url.
# Railway injects a driverless DSN (e.g. ``postgresql://...``); SQLAlchemy
# would resolve that to the sync psycopg2 dialect, which async_engine_from_config
# below rejects.  Normalise the DSN to the asyncpg dialect before use.
db_url = os.environ.get("DATABASE_URL")
if db_url:
    config.set_main_option("sqlalchemy.url", to_async_dsn(db_url))

target_metadata = Base.metadata

logger = logging.getLogger("alembic.env")


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """Run migrations on the given connection."""
    context.configure(connection=connection, target_metadata=target_metadata)

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Create an async engine and run migrations."""
    configuration = config.get_section(config.config_ini_section, {})
    assert configuration is not None

    connectable = async_engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in 'online' (async) mode."""
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
