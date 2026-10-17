"""Regression: the worker idle-wait must not leak task exceptions.

``_interruptible_idle_sleep`` used to wrap each ``event.wait()`` in its own
``asyncio.wait_for`` task.  When neither shutdown nor a queue notification
arrived, both tasks raised ``TimeoutError`` inside a detached task whose
result nobody awaited, so asyncio logged ``Task exception was never
retrieved`` on every idle cycle (~10 s in production).  These tests pin the
new race-then-reap implementation.
"""

from __future__ import annotations

import asyncio
import gc

import pytest

import entrypoints.worker_main as worker_main


async def test_idle_sleep_timeout_does_not_leak_task_exceptions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    loop = asyncio.get_running_loop()
    unretrieved: list[str] = []
    previous_handler = loop.get_exception_handler()
    loop.set_exception_handler(lambda _loop, context: unretrieved.append(context.get("message", "")))

    shutdown = asyncio.Event()
    notify = asyncio.Event()
    monkeypatch.setattr(worker_main, "_shutdown_event", shutdown)
    monkeypatch.setattr(worker_main, "_queue_notify_event", notify)

    try:
        await worker_main._interruptible_idle_sleep(0.01)
        # Let any orphaned task be garbage-collected so asyncio would report a
        # never-retrieved exception if one were left behind.
        await asyncio.sleep(0)
        gc.collect()
        await asyncio.sleep(0)
    finally:
        loop.set_exception_handler(previous_handler)

    assert not any("never retrieved" in message for message in unretrieved), unretrieved


async def test_idle_sleep_wakes_early_on_queue_notification(monkeypatch: pytest.MonkeyPatch) -> None:
    loop = asyncio.get_running_loop()
    shutdown = asyncio.Event()
    notify = asyncio.Event()
    monkeypatch.setattr(worker_main, "_shutdown_event", shutdown)
    monkeypatch.setattr(worker_main, "_queue_notify_event", notify)

    async def _notify_soon() -> None:
        await asyncio.sleep(0.01)
        notify.set()

    helper = asyncio.create_task(_notify_soon())
    start = loop.time()
    await worker_main._interruptible_idle_sleep(5)
    elapsed = loop.time() - start
    await helper

    assert elapsed < 1.0
    assert not notify.is_set()  # the event is cleared after waking


async def test_idle_sleep_wakes_early_on_shutdown(monkeypatch: pytest.MonkeyPatch) -> None:
    loop = asyncio.get_running_loop()
    shutdown = asyncio.Event()
    notify = asyncio.Event()
    monkeypatch.setattr(worker_main, "_shutdown_event", shutdown)
    monkeypatch.setattr(worker_main, "_queue_notify_event", notify)

    async def _shutdown_soon() -> None:
        await asyncio.sleep(0.01)
        shutdown.set()

    helper = asyncio.create_task(_shutdown_soon())
    start = loop.time()
    await worker_main._interruptible_idle_sleep(5)
    elapsed = loop.time() - start
    await helper

    assert elapsed < 1.0


async def test_idle_sleep_falls_back_without_events(monkeypatch: pytest.MonkeyPatch) -> None:
    slept: list[float] = []

    async def _fake_sleep(seconds: float) -> None:
        slept.append(seconds)

    monkeypatch.setattr(worker_main, "_shutdown_event", None)
    monkeypatch.setattr(worker_main, "_queue_notify_event", None)
    monkeypatch.setattr(worker_main, "_interruptible_sleep", _fake_sleep)

    await worker_main._interruptible_idle_sleep(0.5)
    assert slept == [0.5]
