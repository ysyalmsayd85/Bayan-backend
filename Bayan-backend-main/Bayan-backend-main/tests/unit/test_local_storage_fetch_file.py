"""Unit tests for LocalStorageAdapter.fetch_file (P1-3, Phase 2 F4 stream)."""

from __future__ import annotations

import pytest

from infrastructure.adapters.local_storage_adapter import LocalStorageAdapter
from shared.errors import AppError
from shared.result import Ok


async def _drain(iterator) -> bytes:
    chunks: list[bytes] = []
    async for chunk in iterator:
        chunks.append(chunk)
    return b"".join(chunks)


async def test_fetch_file_round_trip(tmp_path) -> None:
    adapter = LocalStorageAdapter(base_path=tmp_path)
    saved = await adapter.save_file(b"hello world", "txt")
    assert saved.is_ok()
    uri = saved.unwrap()

    fetched = await adapter.fetch_file(uri)
    assert fetched.is_ok()
    assert fetched.unwrap() == b"hello world"


async def test_fetch_file_missing(tmp_path) -> None:
    adapter = LocalStorageAdapter(base_path=tmp_path)
    fetched = await adapter.fetch_file(f"local://{tmp_path}/does-not-exist.txt")
    assert fetched.is_err()
    assert fetched.unwrap_err() == AppError.NOT_FOUND


async def test_fetch_file_bad_scheme(tmp_path) -> None:
    adapter = LocalStorageAdapter(base_path=tmp_path)
    fetched = await adapter.fetch_file("https://example.com/x.pdf")
    assert fetched.is_err()
    assert fetched.unwrap_err() == AppError.INVALID_ARGUMENT


async def test_fetch_file_size_matches(tmp_path) -> None:
    adapter = LocalStorageAdapter(base_path=tmp_path)
    uri = (await adapter.save_file(b"x" * 500, "txt")).unwrap()

    fetched = await adapter.fetch_file(uri)
    assert fetched.is_ok()
    assert fetched.unwrap() == b"x" * 500
    size = await adapter.get_file_size(uri)
    assert size.is_ok()
    assert size.unwrap() == 500


async def test_fetch_file_stream_round_trip(tmp_path) -> None:
    # Band-1 (F4): stream=True yields the same bytes as the materialised read,
    # split across bounded chunks.
    adapter = LocalStorageAdapter(base_path=tmp_path)
    uri = (await adapter.save_file(b"s" * (200 * 1024), "txt")).unwrap()

    streamed = await adapter.fetch_file(uri, stream=True)
    assert streamed.is_ok()
    assert await _drain(streamed.unwrap()) == b"s" * (200 * 1024)


async def test_fetch_file_stream_missing(tmp_path) -> None:
    # Band-1 (F4/F7): a missing object is an *up-front* error — it must never
    # be deferred into the stream (downstream would consume quota / open a 200).
    adapter = LocalStorageAdapter(base_path=tmp_path)
    streamed = await adapter.fetch_file(f"local://{tmp_path}/nope.pdf", stream=True)
    assert streamed.is_err()
    assert streamed.unwrap_err() == AppError.NOT_FOUND


async def test_fetch_file_stream_refuses_oversized(tmp_path, monkeypatch) -> None:
    from config.settings import get_settings

    monkeypatch.setattr(get_settings(), "MAX_UPLOAD_BYTES", 100)
    big = tmp_path / "big.txt"
    big.write_bytes(b"x" * 200)
    adapter = LocalStorageAdapter(base_path=tmp_path)

    result = await adapter.fetch_file(f"local://{big}", stream=True)
    assert result.is_err()
    assert result.unwrap_err() == AppError.FILE_TOO_LARGE
