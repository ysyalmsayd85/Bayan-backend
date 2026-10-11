"""Run Alembic migrations as part of ``docker-compose up`` (P4-1).

Waits for the database engine to accept connections (with a bounded retry
loop), then executes ``alembic upgrade head``.  Runs to completion and exits,
so it can be wired as a one-shot docker-compose service that the application
services ``depends_on`` with ``service_completed_successfully``.

This closes the gap where overridden ``command:`` values in docker-compose
skipped migrations, leaving a fresh DB with no schema.

Usage:
    python scripts/run_migrations.py [retries=30] [retry_delay_seconds=2]
"""

from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import sys
import time

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("run_migrations")

_MAKE_ASYNC_ENGINE: bool = True


async def _db_ready(timeout_seconds: float = 60.0, interval: float = 2.0) -> bool:
    """Return True once the configured database accepts a connection."""
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        logger.error("DATABASE_URL is not set; cannot wait for the database.")
        return False

    try:
        from sqlalchemy.ext.asyncio import create_async_engine
    except ImportError:  # pragma: no cover - fallback to time-based wait
        logger.warning("sqlalchemy not importable — proceeding with fixed delay")
        await asyncio.sleep(interval)
        return True

    engine = create_async_engine(dsn, pool_pre_ping=True)
    deadline = time.monotonic() + timeout_seconds
    attempt = 0
    try:
        while True:
            attempt += 1
            try:
                async with engine.connect():
                    logger.info("Database is ready (attempt %d).", attempt)
                    return True
            except Exception as exc:
                if time.monotonic() >= deadline:
                    logger.error("Database did not become ready after %.0fs: %s", timeout_seconds, exc)
                    return False
                logger.info("Waiting for database (attempt %d): %s", attempt, exc)
                await asyncio.sleep(interval)
    finally:
        await engine.dispose()


def _run_alembic() -> int:
    cmd = [sys.executable, "-m", "alembic", "upgrade", "head"]
    logger.info("Running: %s", " ".join(cmd))
    result = subprocess.run(cmd, cwd=_project_root())
    return result.returncode


def _project_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    timeout = float(argv[0]) if len(argv) > 0 else 60.0
    interval = float(argv[1]) if len(argv) > 1 else 2.0

    if not asyncio.run(_db_ready(timeout, interval)):
        return 1
    return _run_alembic()


if __name__ == "__main__":
    raise SystemExit(main())
