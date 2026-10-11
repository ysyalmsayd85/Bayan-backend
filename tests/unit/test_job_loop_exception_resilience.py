"""Regression tests: background job loops must survive non-OSError failures.

Each loop previously caught only ``OSError`` while logging "Unexpected error —
continuing …".  A DB/SQLAlchemy error (or any other non-``OSError``) escaped the
loop, propagated through ``asyncio.gather`` in ``worker_main.main`` and stopped
the whole worker process — which then exited with status 0, so the supervisor
saw a clean stop (a silent outage).

These tests drive each loop through a raised ``RuntimeError`` and assert that it
iterates again instead of dying.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from shared.result import Ok


async def test_account_purge_loop_survives_non_oserror() -> None:
    import infrastructure.jobs.account_purge_job as mod

    shutdown = asyncio.Event()
    calls = 0

    async def use_case(_input: object) -> Ok:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("database connection lost")
        shutdown.set()
        return Ok(SimpleNamespace(purged_count=0))

    uc: Any = use_case
    with patch.object(mod, "_interruptible_sleep", new=AsyncMock()):
        await asyncio.wait_for(
            mod.run_account_purge_loop(uc, initial_delay=0, shutdown_event=shutdown),
            timeout=5,
        )

    assert calls >= 2


async def test_session_cleanup_loop_survives_non_oserror() -> None:
    import infrastructure.jobs.session_cleanup_job as mod

    shutdown = asyncio.Event()
    calls = 0

    async def delete_expired_sessions() -> Ok:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("database connection lost")
        shutdown.set()
        return Ok(0)

    session_repo: Any = SimpleNamespace(delete_expired_sessions=delete_expired_sessions)

    with patch.object(mod, "_interruptible_sleep", new=AsyncMock()):
        await asyncio.wait_for(
            mod.run_session_cleanup_loop(session_repo, initial_delay=0, shutdown_event=shutdown),
            timeout=5,
        )

    assert calls >= 2


async def test_provider_refresh_loop_survives_non_oserror() -> None:
    import infrastructure.jobs.provider_refresh_job as mod

    shutdown = asyncio.Event()
    calls = 0

    async def use_case(_input: object) -> Ok:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("database connection lost")
        shutdown.set()
        return Ok(SimpleNamespace(checked_count=0, updated_count=0))

    uc: Any = use_case
    with patch.object(mod, "_interruptible_sleep", new=AsyncMock()):
        await asyncio.wait_for(
            mod.run_provider_refresh_loop(uc, initial_delay=0, shutdown_event=shutdown),
            timeout=5,
        )

    assert calls >= 2


async def test_content_extraction_loop_survives_non_oserror(monkeypatch: pytest.MonkeyPatch) -> None:
    import infrastructure.jobs.content_extraction_job as mod

    shutdown = asyncio.Event()
    calls = 0

    async def fake_find(_book_repo: object, _limit: int) -> list[tuple[str, str]]:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("database connection lost")
        shutdown.set()
        return []

    # Keep the backoff sleep tiny so the second iteration is reached quickly.
    monkeypatch.setattr(mod, "_IDLE_SLEEP", 0.01)
    monkeypatch.setattr(mod, "_find_books_needing_extraction", fake_find)

    book_repo: Any = object()
    reader_repo: Any = object()
    file_storage: Any = object()
    await asyncio.wait_for(
        mod.run_content_extraction_loop(book_repo, reader_repo, file_storage, shutdown_event=shutdown),
        timeout=5,
    )

    assert calls >= 2
