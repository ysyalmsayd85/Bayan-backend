"""Regression: worker LISTEN/NOTIFY must use the asyncpg driver connection.

``_listen_for_queue_notifications`` previously reached for
``raw.dbapi_connection`` — SQLAlchemy's ``AsyncAdapt_asyncpg_connection``
adapter — which has no ``add_listener`` method.  The call always raised
``AttributeError``, the loop exited immediately, and the supervisor restarted
it every 30 s (a crash-loop that silently disabled NOTIFY-driven wakeups).
The real asyncpg ``Connection`` (which exposes ``add_listener``) lives one
level deeper at ``.driver_connection``.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

import entrypoints.worker_main as worker_main


class _FakeAsyncpgConnection:
    """Stand-in for an asyncpg ``Connection`` (has ``add_listener``)."""

    def __init__(self) -> None:
        self.listeners: list[tuple[str, object]] = []

    async def add_listener(self, channel: str, callback: object) -> None:
        self.listeners.append((channel, callback))


class _FakeDbapiAdapter:
    """Mimics ``AsyncAdapt_asyncpg_connection``: no ``add_listener`` of its own."""

    def __init__(self, driver_connection: _FakeAsyncpgConnection) -> None:
        self.driver_connection = driver_connection


class _FakeRawConnection:
    def __init__(self, dbapi_connection: object) -> None:
        self.dbapi_connection = dbapi_connection


class _FakeConn:
    def __init__(self, raw: _FakeRawConnection) -> None:
        self._raw = raw

    async def get_raw_connection(self) -> _FakeRawConnection:
        return self._raw


class _FakeConnectContext:
    def __init__(self, conn: _FakeConn) -> None:
        self._conn = conn

    async def __aenter__(self) -> _FakeConn:
        return self._conn

    async def __aexit__(self, *exc: object) -> None:
        return None


class _FakeEngine:
    def __init__(self, conn: _FakeConn) -> None:
        self._conn = conn

    def connect(self) -> _FakeConnectContext:
        return _FakeConnectContext(self._conn)


async def test_listen_uses_asyncpg_driver_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    driver = _FakeAsyncpgConnection()
    engine = _FakeEngine(_FakeConn(_FakeRawConnection(_FakeDbapiAdapter(driver))))

    monkeypatch.setattr(worker_main, "get_async_engine", lambda: engine)

    # Exit the poll loop immediately after ``add_listener`` is registered.
    shutdown = asyncio.Event()
    shutdown.set()
    monkeypatch.setattr(worker_main, "_shutdown_event", shutdown)

    await asyncio.wait_for(worker_main._listen_for_queue_notifications("postgresql://ignored"), timeout=5)

    assert driver.listeners, "add_listener was never called on the asyncpg driver connection"
    channel, callback = driver.listeners[0]
    assert channel == worker_main._NOTIFY_CHANNEL
    assert callback is worker_main._on_queue_notification


async def test_listen_falls_back_when_driver_connection_absent(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without ``driver_connection`` the object itself is used (defensive)."""
    connection: Any = _FakeAsyncpgConnection()
    engine = _FakeEngine(_FakeConn(_FakeRawConnection(connection)))

    monkeypatch.setattr(worker_main, "get_async_engine", lambda: engine)

    shutdown = asyncio.Event()
    shutdown.set()
    monkeypatch.setattr(worker_main, "_shutdown_event", shutdown)

    await asyncio.wait_for(worker_main._listen_for_queue_notifications("postgresql://ignored"), timeout=5)

    assert connection.listeners, "add_listener was never called on the fallback connection"
