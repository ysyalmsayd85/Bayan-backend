"""Unit tests for §5.7 / §5.25 — S3 / storage hardening (F-001, L-22).

Covers:
* `R2StorageAdapter._extract_key`: rejects `..` / `//` / leading-slash /
  foreign-scheme handles (path-traversal guard).
* `R2StorageAdapter.download_to_path` / `fetch_file`: bounded object reads
  that refuse objects above the configured byte cap.
* `R2StorageAdapter.download_to_path` (5.25): refuses on HeadObject
  Content-Length *before* calling get_object, then streams to disk in chunks
  with a mid-stream backstop when the size is unknown.
* `LocalStorageAdapter.fetch_file` / `download_to_path`: same cap.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from botocore.exceptions import ClientError

from infrastructure.adapters.local_storage_adapter import LocalStorageAdapter
from infrastructure.adapters.r2_storage_adapter import R2StorageAdapter
from shared.errors import AppError

_PUBLIC = "https://cdn.bayan.app"


def _r2() -> R2StorageAdapter:
    return R2StorageAdapter(
        bucket="b",
        endpoint_url="https://r2.example.invalid",
        access_key_id="key",
        secret_access_key="secret",
        public_base_url=_PUBLIC,
        max_object_bytes=100,
    )


def _fake_body(payload: bytes) -> MagicMock:
    body = MagicMock()
    body.read = MagicMock(return_value=payload)
    return body


def _streaming_body(*parts: bytes) -> MagicMock:
    remaining = list(parts)

    def _read(size: int) -> bytes:
        return remaining.pop(0) if remaining else b""

    body = MagicMock()
    body.read = MagicMock(side_effect=_read)
    return body


class TestR2ExtractKey:
    # ── already-hardened returns ─────────────────────────────────────────
    def test_valid_public_base_handle(self) -> None:
        assert _r2()._extract_key(f"{_PUBLIC}/books/a.pdf") == "books/a.pdf"

    def test_valid_alt_scheme_handle(self) -> None:
        assert _r2()._extract_key("r2://b/books/a.pdf") == "books/a.pdf"

    def test_valid_bare_key(self) -> None:
        assert _r2()._extract_key("books/a.pdf") == "books/a.pdf"

    # ── 5.7 traversal rejections ─────────────────────────────────────────
    @pytest.mark.parametrize(
        "handle",
        [
            f"{_PUBLIC}/books/../x.pdf",
            f"{_PUBLIC}/books/a/../../x.pdf",
            "books//a.pdf",
            "//books/a.pdf",
            "/books/a.pdf",
            r"../../etc/passwd",
            "https://evil.example/x.pdf",
            "s3://other-bucket/books/a.pdf",
            "",  # empty handle
        ],
    )
    def test_rejects_escaping_handles(self, handle: str) -> None:
        assert _r2()._extract_key(handle) is None


class TestR2BoundedReads:
    @pytest.fixture(autouse=True)
    def _dest(self, tmp_path) -> None:
        self._dest = str(tmp_path / "out.bin")

    def test_download_to_path_refuses_oversized(self) -> None:
        adapter = _r2()
        adapter._client = MagicMock()
        adapter._client.get_object.return_value = {"Body": _fake_body(b"x" * 101)}
        result = asyncio.run(adapter.download_to_path(f"{_PUBLIC}/books/a.pdf", self._dest))
        assert result.is_err()
        assert result.unwrap_err() == AppError.FILE_TOO_LARGE
        adapter._client.get_object.assert_called_once_with(Bucket="b", Key="books/a.pdf")

    def test_download_to_path_accepts_within_cap(self) -> None:
        adapter = _r2()
        adapter._client = MagicMock()
        adapter._client.get_object.return_value = {"Body": _streaming_body(b"y" * 50)}
        result = asyncio.run(adapter.download_to_path(f"{_PUBLIC}/books/a.pdf", self._dest))
        assert result.is_ok()
        with open(self._dest, "rb") as f:
            assert f.read() == b"y" * 50

    def test_download_to_path_refuses_on_head_before_get(self) -> None:
        adapter = _r2()
        adapter._client = MagicMock()
        adapter._client.head_object.return_value = {"ContentLength": 101}
        result = asyncio.run(adapter.download_to_path(f"{_PUBLIC}/books/a.pdf", self._dest))
        assert result.is_err()
        assert result.unwrap_err() == AppError.FILE_TOO_LARGE
        # The whole point of L-22: refuse on metadata, never call get_object.
        adapter._client.head_object.assert_called_once_with(Bucket="b", Key="books/a.pdf")
        adapter._client.get_object.assert_not_called()

    def test_download_to_path_head_404_maps_to_not_found(self) -> None:
        adapter = _r2()
        adapter._client = MagicMock()
        adapter._client.head_object.side_effect = ClientError(
            {"Error": {"Code": "NoSuchKey", "Message": "nope"}}, "HeadObject"
        )
        result = asyncio.run(adapter.download_to_path(f"{_PUBLIC}/books/a.pdf", self._dest))
        assert result.is_err()
        assert result.unwrap_err() == AppError.NOT_FOUND
        adapter._client.get_object.assert_not_called()

    def test_download_to_path_midstream_cap_with_unknown_length(self) -> None:
        # head_object reports no Content-Length (None) — the streamed write
        # loop must still refuse once the running total crosses the cap.
        adapter = _r2()
        adapter._client = MagicMock()
        adapter._client.head_object.return_value = {}
        adapter._client.get_object.return_value = {
            "Body": _streaming_body(b"x" * 60, b"y" * 60),
        }
        result = asyncio.run(adapter.download_to_path(f"{_PUBLIC}/books/a.pdf", self._dest))
        assert result.is_err()
        assert result.unwrap_err() == AppError.FILE_TOO_LARGE
        assert not Path(self._dest).exists()

    def test_fetch_file_refuses_oversized(self) -> None:
        adapter = _r2()
        adapter._client = MagicMock()
        adapter._client.get_object.return_value = {"Body": _fake_body(b"z" * 200)}
        result = asyncio.run(adapter.fetch_file(f"{_PUBLIC}/books/a.pdf"))
        assert result.is_err()
        assert result.unwrap_err() == AppError.FILE_TOO_LARGE

    def test_fetch_file_accepts_within_cap(self) -> None:
        adapter = _r2()
        adapter._client = MagicMock()
        adapter._client.get_object.return_value = {"Body": _fake_body(b"w" * 10)}
        result = asyncio.run(adapter.fetch_file(f"{_PUBLIC}/books/a.pdf"))
        assert result.is_ok()
        assert result.unwrap() == b"w" * 10

    def test_download_to_path_404_maps_to_not_found(self) -> None:
        adapter = _r2()
        adapter._client = MagicMock()
        adapter._client.get_object.side_effect = ClientError(
            {"Error": {"Code": "NoSuchKey", "Message": "nope"}}, "GetObject"
        )
        result = asyncio.run(adapter.download_to_path(f"{_PUBLIC}/books/a.pdf", self._dest))
        assert result.is_err()
        assert result.unwrap_err() == AppError.NOT_FOUND

    def test_traversal_handle_rejected_before_client_call(self) -> None:
        adapter = _r2()
        adapter._client = MagicMock()
        result = asyncio.run(adapter.download_to_path(f"{_PUBLIC}/books/../x.pdf", self._dest))
        assert result.is_err()
        assert result.unwrap_err() == AppError.INVALID_ARGUMENT
        adapter._client.get_object.assert_not_called()


class TestR2StreamingFetch:
    """Phase 2 F4 — stream=True returns bounded chunks, not one big blob."""

    @staticmethod
    async def _drain(iterator) -> bytes:
        chunks: list[bytes] = []
        async for chunk in iterator:
            chunks.append(chunk)
        return b"".join(chunks)

    def test_stream_accepts_within_cap(self) -> None:
        adapter = _r2()
        adapter._client = MagicMock()
        adapter._client.get_object.return_value = {
            "Body": _streaming_body(b"%PDF-", b"1.7 ", b"bytes"),
            "ContentLength": 12,
        }
        result = asyncio.run(adapter.fetch_file(f"{_PUBLIC}/books/a.pdf", stream=True))
        assert result.is_ok()
        assert asyncio.run(self._drain(result.unwrap())) == b"%PDF-1.7 bytes"

    def test_stream_refuses_oversized_before_iteration(self) -> None:
        adapter = _r2()
        adapter._client = MagicMock()
        adapter._client.get_object.return_value = {
            "Body": _streaming_body(b"z" * 200),
            "ContentLength": 200,
        }
        result = asyncio.run(adapter.fetch_file(f"{_PUBLIC}/books/a.pdf", stream=True))
        assert result.is_err()
        assert result.unwrap_err() == AppError.FILE_TOO_LARGE

    def test_stream_missing_maps_to_not_found(self) -> None:
        adapter = _r2()
        adapter._client = MagicMock()
        adapter._client.get_object.side_effect = ClientError(
            {"Error": {"Code": "NoSuchKey", "Message": "nope"}}, "GetObject"
        )
        result = asyncio.run(adapter.fetch_file(f"{_PUBLIC}/books/a.pdf", stream=True))
        assert result.is_err()
        assert result.unwrap_err() == AppError.NOT_FOUND

    def test_stream_cap_checked_midstream_when_length_unknown(self) -> None:
        # R2 normally reports ContentLength; without it the cap is still
        # enforced as a backstop while draining the stream.
        adapter = _r2()
        adapter._client = MagicMock()
        adapter._client.get_object.return_value = {
            "Body": _streaming_body(b"x" * 60, b"y" * 60),
        }
        result = asyncio.run(adapter.fetch_file(f"{_PUBLIC}/books/a.pdf", stream=True))
        assert result.is_ok()
        with pytest.raises(RuntimeError):
            asyncio.run(self._drain(result.unwrap()))


class _InMemoryS3:
    """Minimal in-memory S3 double exercising the adapter's real write/read path.

    Patching ``boto3.client`` (rather than the adapter methods) means
    ``save_file``/``fetch_file``/``get_file_size``/``delete_file`` run their
    actual logic against object storage instead of only being inspected.
    """

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.deleted: list[str] = []

    # boto3 passes CamelCase kwargs (Bucket, Key, Body, ...), so accept them via
    # **kwargs rather than naming the parameters (ruff N803).
    def put_object(self, **kwargs: Any) -> dict:
        self.objects[kwargs["Key"]] = kwargs["Body"]
        return {}

    def _body(self, data: bytes) -> MagicMock:
        state = {"pos": 0}

        def _read(size: int = -1) -> bytes:
            pos = state["pos"]
            chunk = data[pos:] if size is None or size < 0 else data[pos : pos + size]
            state["pos"] = pos + len(chunk)
            return chunk

        body = MagicMock()
        body.read = MagicMock(side_effect=_read)
        return body

    def get_object(self, **kwargs: Any) -> dict:
        key = kwargs["Key"]
        if key not in self.objects:
            raise ClientError({"Error": {"Code": "NoSuchKey", "Message": "no"}}, "GetObject")
        data = self.objects[key]
        return {"Body": self._body(data), "ContentLength": len(data)}

    def head_object(self, **kwargs: Any) -> dict:
        key = kwargs["Key"]
        if key not in self.objects:
            raise ClientError({"Error": {"Code": "NoSuchKey", "Message": "no"}}, "HeadObject")
        return {"ContentLength": len(self.objects[key])}

    def delete_object(self, **kwargs: Any) -> dict:
        key = kwargs["Key"]
        self.objects.pop(key, None)
        self.deleted.append(key)
        return {}

    def generate_presigned_url(self, *args: object, **kwargs: object) -> str:
        return "https://signed.example/object"


class TestR2EndToEndRoundTrip:
    def _adapter(self, fake: _InMemoryS3, **kwargs: object) -> R2StorageAdapter:
        with patch("infrastructure.adapters.r2_storage_adapter.boto3.client", return_value=fake):
            return R2StorageAdapter(
                bucket="b",
                endpoint_url="https://r2.example.invalid",
                access_key_id="key",
                secret_access_key="secret",
                public_base_url=_PUBLIC,
                max_object_bytes=1024,
                **kwargs,
            )

    def test_save_fetch_size_delete_roundtrip(self) -> None:
        fake = _InMemoryS3()
        adapter = self._adapter(fake)
        payload = b"%PDF-1.7 hello world"

        url = asyncio.run(adapter.save_file(payload, "pdf")).unwrap()
        assert url.startswith(f"{_PUBLIC}/books/")

        assert asyncio.run(adapter.fetch_file(url)).unwrap() == payload
        assert asyncio.run(adapter.get_file_size(url)).unwrap() == len(payload)

        assert asyncio.run(adapter.delete_file(url)).is_ok()
        assert fake.deleted  # delete actually reached storage
        assert asyncio.run(adapter.fetch_file(url)).unwrap_err() == AppError.NOT_FOUND

    def test_save_with_explicit_key_downloads_to_path(self, tmp_path) -> None:
        fake = _InMemoryS3()
        adapter = self._adapter(fake)

        url = asyncio.run(adapter.save_file(b"content", "txt", object_key="books/x.txt")).unwrap()
        assert url == f"{_PUBLIC}/books/x.txt"

        dest = str(tmp_path / "out.txt")
        assert asyncio.run(adapter.download_to_path(url, dest)).is_ok()
        assert Path(dest).read_bytes() == b"content"

    def test_presigned_mode_returns_signed_url(self) -> None:
        fake = _InMemoryS3()
        adapter = self._adapter(fake, presign=True)
        url = asyncio.run(adapter.get_public_url("books/x.pdf")).unwrap()
        assert url == "https://signed.example/object"


class TestLocalStorageCaps:
    async def test_fetch_file_refuses_oversized_when_settings_capped(self, tmp_path, monkeypatch) -> None:
        from config.settings import get_settings

        monkeypatch.setattr(get_settings(), "MAX_UPLOAD_BYTES", 100)
        big = tmp_path / "big.txt"
        big.write_bytes(b"x" * 200)
        adapter = LocalStorageAdapter(base_path=tmp_path)

        result = await adapter.fetch_file(f"local://{big}")
        assert result.is_err()
        assert result.unwrap_err() == AppError.FILE_TOO_LARGE

    async def test_download_to_path_refuses_oversized(self, tmp_path, monkeypatch) -> None:
        from config.settings import get_settings

        monkeypatch.setattr(get_settings(), "MAX_UPLOAD_BYTES", 100)
        big = tmp_path / "big.txt"
        big.write_bytes(b"x" * 200)
        adapter = LocalStorageAdapter(base_path=tmp_path)

        dest = tmp_path / "out.bin"
        result = await adapter.download_to_path(f"local://{big}", str(dest))
        assert result.is_err()
        assert result.unwrap_err() == AppError.FILE_TOO_LARGE

    async def test_fetch_file_accepts_within_cap(self, tmp_path) -> None:
        adapter = LocalStorageAdapter(base_path=tmp_path)
        uri = (await adapter.save_file(b"hello world", "txt")).unwrap()
        result = await adapter.fetch_file(uri)
        assert result.is_ok()
        assert result.unwrap() == b"hello world"


class TestLocalStorageSaveFilePathTraversal:
    """C-1 — `LocalStorageAdapter.save_file` must reject `..` escapes in object_key.

    Plan 0.1 verification: attempting ``../../../etc/passwd`` as a filename
    must be sanitized/rejected — never written outside the base directory.
    """

    async def test_rejects_relative_escape_object_keys(self, tmp_path) -> None:
        adapter = LocalStorageAdapter(base_path=tmp_path)
        evil_keys = [
            "../../../etc/passwd",
            "../../../../etc/../../etc/passwd",
            "sub/../../../evil.png",
            "avatars/user/../../../../tmp/evil.png",
            "%2e%2e/../../etc/passwd",
        ]
        for key in evil_keys:
            result = await adapter.save_file(b"malicious", "png", object_key=key)
            assert result.is_err(), f"object_key={key!r} was not rejected"
            assert result.unwrap_err() == AppError.INVALID_ARGUMENT, f"object_key={key!r}"

    async def test_escape_write_never_lands_outside_base(self, tmp_path) -> None:
        base = Path(tmp_path)
        escaped = base.parent / "escaped_by_traversal.png"
        if escaped.exists():
            escaped.unlink()

        adapter = LocalStorageAdapter(base_path=base)
        result = await adapter.save_file(
            b"malicious",
            "png",
            object_key="../../../escaped_by_traversal.png",
        )
        assert result.is_err()
        assert not escaped.exists()

    async def test_legitimate_object_key_still_works(self, tmp_path) -> None:
        adapter = LocalStorageAdapter(base_path=tmp_path)
        result = await adapter.save_file(
            b"fine",
            "png",
            object_key="avatars/u1/abc.png",
        )
        assert result.is_ok()
        assert Path(tmp_path / "avatars" / "u1" / "abc.png").exists()
