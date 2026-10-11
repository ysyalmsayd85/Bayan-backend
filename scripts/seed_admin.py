#!/usr/bin/env python
"""Standalone one-shot super-admin seeder using SQLAlchemy.

Usage
-----
    python -m scripts.seed_admin
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys

from infrastructure.adapters.sqlalchemy_admin_repo import SqlalchemyAdminRepo
from infrastructure.admin_seeder import ensure_super_admin
from infrastructure.database.engine import close_db_engine, get_async_session_factory, init_db_engine
from infrastructure.env_helpers import to_async_dsn

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
    stream=sys.stdout,
)
logger = logging.getLogger("seed_admin")


def _require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        logger.critical("Required environment variable %r is missing or empty.", name)
        sys.exit(2)
    return value


def _optional_env(name: str) -> str | None:
    value = os.environ.get(name)
    if value is None:
        return None
    stripped = value.strip().lstrip("@")
    return stripped or None


async def main() -> int:
    logger.info("══ One-shot super-admin seed starting ══")

    dsn = _require_env("DATABASE_URL")
    raw_admin_id = _require_env("ADMIN_ID")

    try:
        admin_id = int(raw_admin_id)
    except ValueError:
        logger.critical("ADMIN_ID must be an integer, got %r.", raw_admin_id)
        return 2

    if admin_id <= 0:
        logger.critical("ADMIN_ID must be positive, got %d.", admin_id)
        return 2

    username = _optional_env("ADMIN_USERNAME")
    full_name = _optional_env("ADMIN_FULL_NAME")

    logger.info("Target: user_id=%d  username=%r  full_name=%r", admin_id, username, full_name)

    logger.info("Initialising DB engine …")
    init_db_engine(to_async_dsn(dsn))

    try:
        session_factory = get_async_session_factory()
        admin_repo = SqlalchemyAdminRepo(session_factory)

        await ensure_super_admin(
            admin_repo=admin_repo,
            admin_id=admin_id,
            username=username,
            full_name=full_name,
        )

        logger.info("══ Seed complete — you can now use /admin in Telegram ══")
        return 0
    finally:
        await close_db_engine()
        logger.info("DB engine closed.")


if __name__ == "__main__":
    try:
        exit_code = asyncio.run(main())
    except KeyboardInterrupt:
        logger.warning("Interrupted.")
        exit_code = 130
    except Exception as exc:
        logger.critical("Unhandled error: %s", exc, exc_info=True)
        exit_code = 1
    sys.exit(exit_code)
