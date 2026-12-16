from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

import entrypoints.library_worker_main as worker


@pytest.mark.asyncio
async def test_main_initializes_local_storage_and_runs_single_loop(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    events: dict[str, object] = {}
    storage_path = str(tmp_path / "storage")

    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@localhost:5432/bayan")
    monkeypatch.delenv("DATABASE_READ_URL", raising=False)
    monkeypatch.setenv("STORAGE_PATH", storage_path)

    settings = SimpleNamespace(STORAGE_BACKEND="local", R2_BUCKET=None)
    monkeypatch.setattr(worker, "get_settings", lambda: settings)
    monkeypatch.setattr(worker, "setup_basic_logging", lambda: events.setdefault("logging", True))
    monkeypatch.setattr(worker, "install_signal_handlers", lambda ev: events.setdefault("signal_event", ev))

    init_db_engine = MagicMock()
    close_db_engine = AsyncMock()
    monkeypatch.setattr(worker, "init_db_engine", init_db_engine)
    monkeypatch.setattr(worker, "close_db_engine", close_db_engine)
    monkeypatch.setattr(worker, "to_async_dsn", lambda url: f"async+{url}")

    session_factory = MagicMock(name="session_factory")
    monkeypatch.setattr(worker, "get_async_session_factory", lambda: session_factory)

    local_storage = MagicMock(name="local_storage")
    local_ctor = MagicMock(return_value=local_storage)
    monkeypatch.setattr(worker, "LocalStorageAdapter", local_ctor)
    r2_ctor = MagicMock()
    monkeypatch.setattr(worker, "R2StorageAdapter", SimpleNamespace(from_settings=r2_ctor))

    reader_repo = MagicMock(name="reader_repo")
    book_repo = MagicMock(name="book_repo")
    reader_ctor = MagicMock(return_value=reader_repo)
    book_ctor = MagicMock(return_value=book_repo)
    monkeypatch.setattr(worker, "SqlalchemyReaderRepo", reader_ctor)
    monkeypatch.setattr(worker, "SqlalchemyBookRepo", book_ctor)

    async def fake_loop(book, reader, storage, *, shutdown_event):
        events["loop_args"] = (book, reader, storage)
        events["loop_shutdown_event"] = shutdown_event
        events["shutdown_is_set_during_loop"] = shutdown_event.is_set()

    loop = AsyncMock(side_effect=fake_loop)
    monkeypatch.setattr(worker, "run_content_extraction_loop", loop)

    await worker.main()

    init_db_engine.assert_called_once_with(
        "async+postgresql://user:pass@localhost:5432/bayan", echo=False, read_url=None
    )
    local_ctor.assert_called_once_with(base_path=storage_path)
    r2_ctor.assert_not_called()
    reader_ctor.assert_called_once_with(session_factory)
    book_ctor.assert_called_once_with(session_factory)
    loop.assert_awaited_once()
    assert events["loop_args"] == (book_repo, reader_repo, local_storage)
    assert events["loop_shutdown_event"] is events["signal_event"]
    assert events["shutdown_is_set_during_loop"] is False
    assert isinstance(events["signal_event"], asyncio.Event)
    close_db_engine.assert_awaited_once()


@pytest.mark.asyncio
async def test_main_uses_r2_storage_and_read_replica(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@localhost:5432/bayan")
    monkeypatch.setenv("DATABASE_READ_URL", "postgresql://user:pass@replica:5432/bayan")
    monkeypatch.setenv("STORAGE_PATH", str(tmp_path / "ignored"))

    settings = SimpleNamespace(STORAGE_BACKEND="r2", R2_BUCKET="books")
    monkeypatch.setattr(worker, "get_settings", lambda: settings)
    monkeypatch.setattr(worker, "setup_basic_logging", lambda: None)
    monkeypatch.setattr(worker, "install_signal_handlers", lambda ev: None)

    init_db_engine = MagicMock()
    monkeypatch.setattr(worker, "init_db_engine", init_db_engine)
    monkeypatch.setattr(worker, "close_db_engine", AsyncMock())
    monkeypatch.setattr(worker, "to_async_dsn", lambda url: f"async+{url}")
    monkeypatch.setattr(worker, "get_async_session_factory", lambda: MagicMock())
    monkeypatch.setattr(worker, "SqlalchemyReaderRepo", MagicMock(return_value=MagicMock()))
    monkeypatch.setattr(worker, "SqlalchemyBookRepo", MagicMock(return_value=MagicMock()))

    local_ctor = MagicMock()
    monkeypatch.setattr(worker, "LocalStorageAdapter", local_ctor)
    r2_storage = MagicMock(name="r2_storage")
    from_settings = MagicMock(return_value=r2_storage)
    monkeypatch.setattr(worker, "R2StorageAdapter", SimpleNamespace(from_settings=from_settings))

    loop = AsyncMock()
    monkeypatch.setattr(worker, "run_content_extraction_loop", loop)

    await worker.main()

    init_db_engine.assert_called_once_with(
        "async+postgresql://user:pass@localhost:5432/bayan",
        echo=False,
        read_url="async+postgresql://user:pass@replica:5432/bayan",
    )
    from_settings.assert_called_once_with(settings)
    local_ctor.assert_not_called()
    assert loop.await_args.args[2] is r2_storage


@pytest.mark.asyncio
async def test_main_closes_db_when_loop_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@localhost:5432/bayan")
    monkeypatch.delenv("DATABASE_READ_URL", raising=False)

    settings = SimpleNamespace(STORAGE_BACKEND="local", R2_BUCKET=None)
    monkeypatch.setattr(worker, "get_settings", lambda: settings)
    monkeypatch.setattr(worker, "setup_basic_logging", lambda: None)
    monkeypatch.setattr(worker, "install_signal_handlers", lambda ev: None)
    monkeypatch.setattr(worker, "init_db_engine", MagicMock())
    close_db_engine = AsyncMock()
    monkeypatch.setattr(worker, "close_db_engine", close_db_engine)
    monkeypatch.setattr(worker, "to_async_dsn", lambda url: url)
    monkeypatch.setattr(worker, "get_async_session_factory", lambda: MagicMock())
    monkeypatch.setattr(worker, "LocalStorageAdapter", MagicMock(return_value=MagicMock()))
    monkeypatch.setattr(worker, "SqlalchemyReaderRepo", MagicMock(return_value=MagicMock()))
    monkeypatch.setattr(worker, "SqlalchemyBookRepo", MagicMock(return_value=MagicMock()))
    monkeypatch.setattr(worker, "run_content_extraction_loop", AsyncMock(side_effect=RuntimeError("boom")))

    with pytest.raises(RuntimeError, match="boom"):
        await worker.main()

    close_db_engine.assert_awaited_once()


def test_library_worker_does_not_import_core_bootstrap() -> None:
    source = (worker.__file__ and open(worker.__file__).read()) or ""
    forbidden = [
        "setup_dependencies",
        "FakeBot",
        "bootstrap",
        "telegram",
        "aiogram",
        "run_harvest",
        "monitoring",
        "session_cleanup",
    ]
    for token in forbidden:
        assert token not in source
