"""Tests for shared/asyncio_utils.py — safe_task and friends."""

from __future__ import annotations

import asyncio

import pytest

from shared.asyncio_utils import (
    _LIVE_TASKS,
    cancel_all_safe_tasks,
    running_safe_tasks,
    safe_task,
)

pytestmark = pytest.mark.asyncio


class TestSafeTask:
    """Tests for safe_task — fire-and-forget background tasks."""

    async def _noop(self) -> str:
        return "done"

    async def _slow(self) -> None:
        await asyncio.sleep(10)

    async def _fail(self) -> None:
        raise ValueError("task failed")

    async def test_basic_safe_task(self) -> None:
        task = safe_task(self._noop(), name="test_noop")
        result = await task
        assert result == "done"
        # Task should have been removed from registry after completion
        assert task not in _LIVE_TASKS

    async def test_running_safe_tasks_returns_snapshot(self) -> None:
        task = safe_task(self._slow(), name="test_slow")
        snapshot = running_safe_tasks()
        assert task in snapshot
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    async def test_cancel_all_safe_tasks(self) -> None:
        task1 = safe_task(self._slow(), name="cancel1")
        task2 = safe_task(self._slow(), name="cancel2")
        await cancel_all_safe_tasks(timeout=2.0)
        assert task1.done()
        assert task2.done()

    async def test_task_exception_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level("ERROR")
        task = safe_task(self._fail(), name="will_fail")
        await asyncio.gather(task, return_exceptions=True)
        assert "Unhandled exception" in caplog.text
        assert "will_fail" in caplog.text

    async def test_timeout_triggers(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level("ERROR")
        task = safe_task(self._slow(), name="timeout_test", timeout=0.05)
        await asyncio.gather(task, return_exceptions=True)
        assert "TIMED OUT" in caplog.text
        assert "timeout_test" in caplog.text

    async def test_cancelled_task_logs_debug(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level("DEBUG")
        task = safe_task(self._slow(), name="cancel_debug")
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        assert "Task cancelled" in caplog.text
        assert "cancel_debug" in caplog.text

    async def test_cleanup_after_all_tasks(self) -> None:
        t1 = safe_task(self._noop(), name="clean1")
        t2 = safe_task(self._noop(), name="clean2")
        await asyncio.gather(t1, t2)
        await asyncio.sleep(0)
        for t in (t1, t2):
            assert t not in _LIVE_TASKS
