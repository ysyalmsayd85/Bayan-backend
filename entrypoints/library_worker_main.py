"""Dedicated Library Worker process.

Runs only book-content extraction with minimal infrastructure:
DB engine + configured file storage + reader/book repositories.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os

from application.ports.external.file_storage_port import FileStoragePort
from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.reader_repo import ReaderRepo
from config.settings import get_settings
from entrypoints._lifecycle import install_signal_handlers, setup_basic_logging
from infrastructure.adapters.local_storage_adapter import LocalStorageAdapter
from infrastructure.adapters.r2_storage_adapter import R2StorageAdapter
from infrastructure.adapters.sqlalchemy_book_repo import SqlalchemyBookRepo
from infrastructure.adapters.sqlalchemy_reader_repo import SqlalchemyReaderRepo
from infrastructure.database.engine import close_db_engine, get_async_session_factory, init_db_engine
from infrastructure.env_helpers import to_async_dsn
from infrastructure.jobs.content_extraction_job import run_content_extraction_loop

logger = logging.getLogger("bayan.library_worker")


def _build_file_storage() -> FileStoragePort:
    settings = get_settings()
    if settings.STORAGE_BACKEND == "r2":
        storage: FileStoragePort = R2StorageAdapter.from_settings(settings)
        logger.info("[LibraryWorker] Object storage: Cloudflare R2 (bucket=%s).", settings.R2_BUCKET)
        return storage

    storage_path = os.environ.get("STORAGE_PATH") or "./data/storage"
    storage = LocalStorageAdapter(base_path=storage_path)
    logger.info("[LibraryWorker] Object storage: local filesystem (%s).", storage_path)
    return storage


def _init_database() -> None:
    db_url = os.environ.get("DATABASE_URL", "")
    if not db_url:
        raise RuntimeError("Required environment variable DATABASE_URL is not set")

    read_url_raw = os.environ.get("DATABASE_READ_URL", "")
    init_db_engine(
        to_async_dsn(db_url),
        echo=False,
        read_url=to_async_dsn(read_url_raw) if read_url_raw else None,
    )
    logger.info("[LibraryWorker] Database engine initialized.")


async def main() -> None:
    setup_basic_logging()
    logger.info("═══════════════════════════════════════════")
    logger.info("  Library Worker — starting up")
    logger.info("═══════════════════════════════════════════")

    get_settings()
    shutdown_event = asyncio.Event()
    install_signal_handlers(shutdown_event)

    loop_task: asyncio.Task[None] | None = None
    db_initialized = False
    try:
        _init_database()
        db_initialized = True

        session_factory = get_async_session_factory()
        file_storage = _build_file_storage()
        reader_repo: ReaderRepo = SqlalchemyReaderRepo(session_factory)
        # book_repo is currently part of the extraction loop signature; keep
        # construction minimal and local to this process.
        book_repo: BookRepo = SqlalchemyBookRepo(session_factory)

        logger.info("[LibraryWorker] Starting content extraction loop.")
        loop_task = asyncio.create_task(
            run_content_extraction_loop(
                book_repo,
                reader_repo,
                file_storage,
                shutdown_event=shutdown_event,
            )
        )
        await loop_task
    except asyncio.CancelledError:
        if shutdown_event.is_set():
            logger.info("[LibraryWorker] Cancelled during shutdown.")
        else:
            raise
    except Exception:
        logger.exception("[LibraryWorker] Fatal error.")
        raise
    finally:
        shutdown_event.set()
        if loop_task is not None and not loop_task.done():
            loop_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await loop_task
        if db_initialized:
            await close_db_engine()
        logger.info("══ Library Worker shutdown complete. Bye! ══")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("[LibraryWorker] KeyboardInterrupt at top level — exiting cleanly.")
