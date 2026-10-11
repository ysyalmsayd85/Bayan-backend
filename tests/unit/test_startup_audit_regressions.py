"""Regression tests for the production startup-log audit fixes.

Covers:
  * DI wiring idempotency (no false "already wired" warning, no re-wire).
  * Worker loop supervision (a crashed loop restarts instead of killing the
    worker with a clean-looking exit).
  * RBAC seeding advisory lock (serialised on PostgreSQL, no-op elsewhere).
  * ``start_api_and_bot.sh`` preserving child exit codes and restarting
    sidecars.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from infrastructure.bootstrap import FakeBot, setup_dependencies
from infrastructure.database.seed_rbac import _acquire_seed_lock

_REPO_ROOT = Path(__file__).resolve().parents[2]


class TestDiWiringIdempotency:
    async def test_repeat_wiring_is_a_noop(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level("WARNING")
        bot = FakeBot()

        # FakeBot (like DepsBot) creates an *empty* container in __init__, so
        # the previous `hasattr(bot, "_di_container")` guard warned on the
        # first call and re-wired on the second.  The dedicated flag starts
        # clean.
        assert hasattr(bot, "_di_container")
        assert getattr(bot, "_di_wired", False) is False

        bot._di_wired = True
        with patch(
            "infrastructure.bootstrap._create_redis_client",
            new=AsyncMock(side_effect=AssertionError("I/O must not be created on a re-wire")),
        ):
            await setup_dependencies(bot)

        assert "already wired" in caplog.text


class TestWorkerSupervision:
    async def test_crashed_loop_is_restarted(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import entrypoints.worker_main as wm

        shutdown = asyncio.Event()
        monkeypatch.setattr(wm, "_shutdown_event", shutdown)
        monkeypatch.setattr(wm, "_ERROR_SLEEP", 0.0)

        calls = 0

        async def factory() -> None:
            nonlocal calls
            calls += 1
            if calls < 3:
                raise RuntimeError("loop exploded")
            shutdown.set()

        await asyncio.wait_for(wm._supervise("test-loop", factory), timeout=5)
        assert calls == 3

    async def test_supervise_returns_immediately_when_shutdown_set(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import entrypoints.worker_main as wm

        shutdown = asyncio.Event()
        shutdown.set()
        monkeypatch.setattr(wm, "_shutdown_event", shutdown)

        calls = 0

        async def factory() -> None:
            nonlocal calls
            calls += 1

        await wm._supervise("test-loop", factory)
        assert calls == 0


class _FakeDialect:
    def __init__(self, name: str) -> None:
        self.name = name


class _FakeBind:
    def __init__(self, name: str) -> None:
        self.dialect = _FakeDialect(name)


class _FakeSession:
    def __init__(self, dialect_name: str) -> None:
        self._bind = _FakeBind(dialect_name)
        self.executed: list[tuple[str, Any]] = []

    def get_bind(self) -> _FakeBind:
        return self._bind

    async def execute(self, statement: Any, params: Any = None) -> None:
        self.executed.append((str(statement), params))


class TestSeedRbacAdvisoryLock:
    async def test_no_lock_on_sqlite(self) -> None:
        session = _FakeSession("sqlite")
        await _acquire_seed_lock(session)  # type: ignore[arg-type]
        assert session.executed == []

    async def test_lock_on_postgresql(self) -> None:
        session = _FakeSession("postgresql")
        await _acquire_seed_lock(session)  # type: ignore[arg-type]
        assert len(session.executed) == 1
        assert "pg_advisory_xact_lock" in session.executed[0][0]


class TestStartScriptSupervision:
    def test_exit_code_is_not_clobbered_and_sidecars_restart(self) -> None:
        script = (_REPO_ROOT / "start_api_and_bot.sh").read_text()
        # The old form reduced `wait -n`'s status to 0 and never restarted.
        assert 'wait -n "$API_PID" "$BOT_PID" "$WORKER_PID" 2>/dev/null || true' not in script
        assert 'wait -n "${_pids[@]}" || _status=$?' in script
        assert "restart_sidecar bot" in script
        assert "restart_sidecar worker" in script
