"""infrastructure/adapters/r2_storage_adapter.py.

────────────────────────────────────────────────────────────────────────────────
Infrastructure Adapter – Cloudflare R2 Object Storage.

BAYAN MIGRATION (Centralized Core — Step 2)
───────────────────────────────────────────
Production implementation of ``FileStoragePort`` that persists book bytes
to a Cloudflare R2 bucket (S3-compatible) and returns a *universal* HTTPS
URL — the value stored in ``Book.file_url`` and consumed identically by the
Telegram, Web, and Mobile presentation layers.  This replaces Telegram's
``file_id`` as the canonical download reference.

Design
──────
* The R2 endpoint is S3-compatible, so we use ``boto3``'s ``s3`` client.
  R2 expects ``region_name="auto"`` and SigV4.
* ``boto3`` is synchronous; every network call is offloaded with
  ``asyncio.to_thread`` — the same non-blocking pattern the local adapter
  uses for ``os.remove`` / ``os.stat`` — so the event loop is never blocked.
* ``save_file`` returns the canonical public URL ``f"{public_base}/{key}"``.
  ``get_public_url`` returns that same URL for public buckets, or a
  short-lived presigned GET URL when ``presign=True`` (private bucket mode).
* ``delete_file`` / ``get_file_size`` accept the handle returned by
  ``save_file`` (the public URL) and map it back to the object key.

Error mapping
─────────────
Transport / credential failures are translated to the same ``AppError``
values the ``LocalStorageAdapter`` uses, so callers can pattern-match
uniformly regardless of backend:
``INVALID_ARGUMENT``, ``NOT_FOUND``, ``STORAGE_UNAVAILABLE``, ``STORAGE_ERROR``.
"""

from __future__ import annotations

import asyncio
import logging
import os
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any, Final

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError, EndpointConnectionError

from application.ports.external.file_storage_port import FileStoragePort
from shared.errors import AppError
from shared.result import Result

logger = logging.getLogger(__name__)

# ── Constants ─────────────────────────────────────────────────────────────────

_DEFAULT_PREFIX: Final[str] = "books/"
_DEFAULT_REGION: Final[str] = "auto"  # Cloudflare R2 requires "auto"
_ALT_SCHEME: Final[str] = "r2://"  # fallback handle form when no public base

_ALLOWED_EXTENSIONS: Final[frozenset[str]] = frozenset(
    {
        "epub",
        "pdf",
        "mobi",
        "azw",
        "azw3",
        "djvu",
        "fb2",
        "txt",
        "docx",
        "zip",
        "cbz",
        "cbr",
        "png",
        "jpg",
        "jpeg",
        "webp",
        "gif",
    }
)

_MIME_MAP: Final[dict[str, str]] = {
    "pdf": "application/pdf",
    "epub": "application/epub+zip",
    "mobi": "application/x-mobipocket-ebook",
    "azw": "application/vnd.amazon.ebook",
    "azw3": "application/vnd.amazon.ebook",
    "djvu": "image/vnd.djvu",
    "fb2": "application/x-fictionbook+xml",
    "txt": "text/plain",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "zip": "application/zip",
    "cbz": "application/vnd.comicbook+zip",
    "cbr": "application/vnd.comicbook-rar",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
    "gif": "image/gif",
}

# S3/R2 "not found" markers across head_object / get_object / delete_object.
_NOT_FOUND_CODES: Final[frozenset[str]] = frozenset({"404", "NoSuchKey", "NotFound"})

_DEFAULT_MAX_OBJECT_BYTES: Final[int] = 200 * 1024 * 1024  # 200 MB


def _bulk_max_bytes(settings: Any) -> int:
    """Derive the per-book upload ceiling from settings (bytes)."""
    return int(getattr(settings, "BULK_UPLOAD_MAX_SIZE_MB", 200)) * 1024 * 1024


class _DownloadTooLargeError(Exception):
    """Raised mid-stream when a download crosses the configured size cap."""

    def __init__(self, key: str, limit: int) -> None:
        super().__init__(f"object {key} exceeds {limit}-byte cap")
        self.key = key
        self.limit = limit


class R2StorageAdapter(FileStoragePort):
    """Cloudflare R2 storage adapter (S3-compatible) for the ``FileStoragePort``.

    Parameters
    ----------
    ──────────
    bucket:
        R2 bucket name.
    endpoint_url:
        S3-compatible endpoint, e.g.
        ``https://<account_id>.r2.cloudflarestorage.com``.
    access_key_id / secret_access_key:
        R2 S3 credentials.
    public_base_url:
        Public HTTPS base (R2 public bucket domain or CDN/custom domain),
        e.g. ``https://files.bayan.app``.  Concatenated with the object key
        to form the universal URL.  Required for public mode.
    region:
        S3 region; R2 expects ``"auto"``.
    prefix:
        Key prefix under which objects are stored (default ``"books/"``).
    presign:
        When True, ``get_public_url`` issues short-lived presigned GET URLs
        instead of returning the public URL (private-bucket mode).
    presign_expiry:
        Presigned URL lifetime in seconds.

    """

    def __init__(
        self,
        *,
        bucket: str,
        endpoint_url: str,
        access_key_id: str,
        secret_access_key: str,
        public_base_url: str | None = None,
        region: str = _DEFAULT_REGION,
        prefix: str = _DEFAULT_PREFIX,
        presign: bool = False,
        presign_expiry: int = 3600,
        max_object_bytes: int = 0,
    ) -> None:
        """Initialize the R2 storage adapter."""
        if not bucket:
            raise ValueError("R2StorageAdapter requires a non-empty bucket name.")
        if not endpoint_url:
            raise ValueError("R2StorageAdapter requires a non-empty endpoint_url.")

        self._bucket: str = bucket
        self._public_base: str | None = public_base_url.rstrip("/") if public_base_url else None
        self._prefix: str = prefix if prefix.endswith("/") or prefix == "" else f"{prefix}/"
        self._presign: bool = presign
        self._presign_expiry: int = presign_expiry
        # F-001 (5.7): cap how many bytes download_to_path is willing to read
        # from a single object; 0 disables the cap.
        self._max_object_bytes: int = max_object_bytes

        # boto3 s3 client is created once; its low-level operations are
        # thread-safe and we always invoke them through asyncio.to_thread.
        self._client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
            region_name=region,
            config=Config(
                signature_version="s3v4",
                retries={"max_attempts": 3, "mode": "standard"},
            ),
        )
        logger.info(
            "R2StorageAdapter: bucket=%s endpoint=%s public_base=%s presign=%s",
            self._bucket,
            endpoint_url,
            self._public_base,
            self._presign,
        )

    # ──────────────────────────────────────────────────────────────────────
    # Construction helper
    # ──────────────────────────────────────────────────────────────────────

    @classmethod
    def from_settings(cls, settings: Any) -> R2StorageAdapter:
        """Build the adapter from the process-wide ``Settings`` singleton.

        Reads ``R2_*`` fields and the derived ``effective_r2_endpoint``.
        ``Settings`` validates completeness at boot when STORAGE_BACKEND='r2',
        so the values here are guaranteed present.
        """
        return cls(
            bucket=settings.R2_BUCKET,
            endpoint_url=settings.effective_r2_endpoint,
            access_key_id=settings.R2_ACCESS_KEY_ID,
            secret_access_key=settings.R2_SECRET_ACCESS_KEY,
            public_base_url=settings.R2_PUBLIC_BASE_URL,
            presign_expiry=getattr(settings, "R2_PRESIGN_EXPIRY", 3600),
            max_object_bytes=max(
                getattr(settings, "MAX_UPLOAD_BYTES", 10 * 1024 * 1024),
                _bulk_max_bytes(settings),
            ),
        )

    # ──────────────────────────────────────────────────────────────────────
    # FileStoragePort implementation — Write
    # ──────────────────────────────────────────────────────────────────────

    async def save_file(
        self,
        file_data: bytes,
        extension: str,
        object_key: str | None = None,
    ) -> Result[str, AppError]:
        """Upload *file_data* to R2 and return its canonical public URL."""
        if not file_data:
            return Result.err(AppError.INVALID_ARGUMENT)

        if object_key is not None:
            key = object_key
            ext_for_mime = extension.lstrip(".").lower()
        else:
            clean_ext = _sanitize_extension(extension)
            if clean_ext is None:
                logger.warning("R2StorageAdapter.save_file: rejected extension=%r", extension)
                return Result.err(AppError.INVALID_ARGUMENT)
            key = f"{self._prefix}{uuid.uuid4().hex}.{clean_ext}"
            ext_for_mime = clean_ext
        content_type = _MIME_MAP.get(ext_for_mime, "application/octet-stream")

        try:
            await asyncio.to_thread(
                self._client.put_object,
                Bucket=self._bucket,
                Key=key,
                Body=file_data,
                ContentType=content_type,
            )
        except EndpointConnectionError as exc:
            logger.error("R2StorageAdapter.save_file: endpoint unreachable — %s", exc)
            return Result.err(AppError.STORAGE_UNAVAILABLE)
        except ClientError as exc:
            return _map_client_error_str(exc, "save_file", key)
        except BotoCoreError as exc:
            logger.error("R2StorageAdapter.save_file: boto core error — %s", exc)
            return Result.err(AppError.STORAGE_UNAVAILABLE)
        except OSError as exc:
            logger.exception("R2StorageAdapter.save_file: unexpected — %s", exc)
            return Result.err(AppError.STORAGE_ERROR)

        url = self._public_url_for(key)
        logger.debug(
            "R2StorageAdapter.save_file: stored key=%s (%d bytes) -> %s",
            key,
            len(file_data),
            url,
        )
        return Result.ok(url)

    # ──────────────────────────────────────────────────────────────────────
    # FileStoragePort implementation — Read (public URL resolution)
    # ──────────────────────────────────────────────────────────────────────

    async def get_public_url(self, file_uri: str) -> Result[str, AppError]:
        """Return a fetchable URL for a previously stored handle.

        Public-bucket mode returns the canonical public URL unchanged.
        Private-bucket mode (``presign=True``) issues a short-lived
        presigned GET URL bounded by ``presign_expiry`` seconds.
        """
        key = self._extract_key(file_uri)
        if key is None:
            logger.warning("R2StorageAdapter.get_public_url: unrecognised handle=%r", file_uri)
            return Result.err(AppError.INVALID_ARGUMENT)

        if not self._presign:
            return Result.ok(self._public_url_for(key))

        try:
            url: str = await asyncio.to_thread(
                self._client.generate_presigned_url,
                "get_object",
                Params={"Bucket": self._bucket, "Key": key},
                ExpiresIn=self._presign_expiry,
            )
        except EndpointConnectionError as exc:
            logger.error("R2StorageAdapter.get_public_url: endpoint unreachable — %s", exc)
            return Result.err(AppError.STORAGE_UNAVAILABLE)
        except (ClientError, BotoCoreError) as exc:
            logger.error("R2StorageAdapter.get_public_url: sign error key=%s — %s", key, exc)
            return Result.err(AppError.STORAGE_ERROR)
        except OSError as exc:
            logger.exception("R2StorageAdapter.get_public_url: unexpected — %s", exc)
            return Result.err(AppError.STORAGE_ERROR)

        return Result.ok(url)

    # ──────────────────────────────────────────────────────────────────────
    # FileStoragePort implementation — Delete
    # ──────────────────────────────────────────────────────────────────────

    async def delete_file(self, file_uri: str) -> Result[None, AppError]:
        """Remove the object identified by *file_uri*.  Idempotent."""
        if not file_uri:
            return Result.err(AppError.INVALID_ARGUMENT)

        key = self._extract_key(file_uri)
        if key is None:
            return Result.err(AppError.INVALID_ARGUMENT)

        try:
            # S3/R2 delete_object is idempotent: deleting a missing key succeeds.
            await asyncio.to_thread(
                self._client.delete_object,
                Bucket=self._bucket,
                Key=key,
            )
        except EndpointConnectionError as exc:
            logger.error("R2StorageAdapter.delete_file: endpoint unreachable — %s", exc)
            return Result.err(AppError.STORAGE_UNAVAILABLE)
        except ClientError as exc:
            code = _error_code(exc)
            if code in _NOT_FOUND_CODES:
                logger.debug("R2StorageAdapter.delete_file: already absent — key=%s", key)
                return Result.ok(None)
            logger.error("R2StorageAdapter.delete_file: client error key=%s — %s", key, exc)
            return Result.err(AppError.STORAGE_ERROR)
        except BotoCoreError as exc:
            logger.error("R2StorageAdapter.delete_file: boto core error — %s", exc)
            return Result.err(AppError.STORAGE_UNAVAILABLE)
        except OSError as exc:
            logger.exception("R2StorageAdapter.delete_file: unexpected — %s", exc)
            return Result.err(AppError.STORAGE_ERROR)

        logger.debug("R2StorageAdapter.delete_file: removed key=%s", key)
        return Result.ok(None)

    # ──────────────────────────────────────────────────────────────────────
    # FileStoragePort implementation — Introspection
    # ──────────────────────────────────────────────────────────────────────

    # ──────────────────────────────────────────────────────────────────────
    # FileStoragePort implementation — Download
    # ──────────────────────────────────────────────────────────────────────

    async def download_to_path(
        self,
        file_uri: str,
        local_path: str,
    ) -> Result[None, AppError]:
        """Download the object identified by *file_uri* to *local_path*."""
        key = self._extract_key(file_uri)
        if key is None:
            return Result.err(AppError.INVALID_ARGUMENT)

        # L-22 (5.25): bound the download up front via HeadObject metadata so an
        # oversized object is refused *before* any body bytes are transferred,
        # instead of after reading the whole object into memory like the 5.7
        # bound-read fix did. get_object is only issued once the size is known.
        if self._max_object_bytes > 0:
            try:
                head = await asyncio.to_thread(
                    self._client.head_object,
                    Bucket=self._bucket,
                    Key=key,
                )
            except ClientError as exc:
                code = _error_code(exc)
                if code in _NOT_FOUND_CODES:
                    return Result.err(AppError.NOT_FOUND)
                logger.error(
                    "R2StorageAdapter.download_to_path: head client error key=%s — %s",
                    key,
                    exc,
                )
                return Result.err(AppError.STORAGE_ERROR)
            except EndpointConnectionError as exc:
                logger.error("R2StorageAdapter.download_to_path: endpoint unreachable — %s", exc)
                return Result.err(AppError.STORAGE_UNAVAILABLE)
            except BotoCoreError as exc:
                logger.error("R2StorageAdapter.download_to_path: boto core error — %s", exc)
                return Result.err(AppError.STORAGE_UNAVAILABLE)
            except OSError as exc:
                logger.exception("R2StorageAdapter.download_to_path: unexpected — %s", exc)
                return Result.err(AppError.STORAGE_ERROR)

            content_length = head.get("ContentLength")
            if isinstance(content_length, int) and content_length > self._max_object_bytes:
                logger.warning(
                    "R2StorageAdapter.download_to_path: object key=%s is %d bytes, exceeds %d-byte cap — refusing.",
                    key,
                    content_length,
                    self._max_object_bytes,
                )
                return Result.err(AppError.FILE_TOO_LARGE)

        try:
            response: dict = await asyncio.to_thread(
                self._client.get_object,
                Bucket=self._bucket,
                Key=key,
            )
            body = response.get("Body")
            if body is None:
                return Result.err(AppError.STORAGE_ERROR)

            # L-22 (5.25): stream the body straight to disk in bounded chunks
            # rather than buffering the entire object in RAM; the running total
            # is a backstop cap even when R2 does not report a Content-Length.
            chunk_size = 64 * 1024
            total = 0
            with open(local_path, "wb") as f:
                while True:
                    chunk: bytes = await asyncio.to_thread(body.read, chunk_size)
                    if not chunk:
                        break
                    total += len(chunk)
                    if self._max_object_bytes > 0 and total > self._max_object_bytes:
                        logger.warning(
                            "R2StorageAdapter.download_to_path: object key=%s exceeds %d-byte cap mid-stream.",
                            key,
                            self._max_object_bytes,
                        )
                        f.flush()
                        os.fsync(f.fileno())
                        raise _DownloadTooLargeError(key, self._max_object_bytes)
                    f.write(chunk)
        except _DownloadTooLargeError as exc:
            logger.warning(
                "R2StorageAdapter.download_to_path: object key=%s exceeds %d-byte cap — removing partial file.",
                exc.key,
                exc.limit,
            )
            try:
                Path(local_path).unlink(missing_ok=True)
            except OSError:
                pass
            return Result.err(AppError.FILE_TOO_LARGE)
        except ClientError as exc:
            code = _error_code(exc)
            if code in _NOT_FOUND_CODES:
                return Result.err(AppError.NOT_FOUND)
            logger.error(
                "R2StorageAdapter.download_to_path: client error key=%s — %s",
                key,
                exc,
            )
            return Result.err(AppError.STORAGE_ERROR)
        except EndpointConnectionError as exc:
            logger.error("R2StorageAdapter.download_to_path: endpoint unreachable — %s", exc)
            return Result.err(AppError.STORAGE_UNAVAILABLE)
        except BotoCoreError as exc:
            logger.error("R2StorageAdapter.download_to_path: boto core error — %s", exc)
            return Result.err(AppError.STORAGE_UNAVAILABLE)
        except OSError as exc:
            logger.exception("R2StorageAdapter.download_to_path: unexpected — %s", exc)
            return Result.err(AppError.STORAGE_ERROR)

        logger.debug(
            "R2StorageAdapter.download_to_path: downloaded key=%s -> %s",
            key,
            local_path,
        )
        return Result.ok(None)

    # ──────────────────────────────────────────────────────────────────────
    # Presigned Upload URL (Bulk Ingestion Pipeline)
    # ──────────────────────────────────────────────────────────────────────

    async def generate_presigned_upload_url(
        self,
        object_key: str,
        content_type: str,
        max_size: int,
    ) -> Result[str, AppError]:
        """Generate a presigned PUT URL for browser-based direct upload.

        The URL expires in 1 hour (presign_expiry).  The client uses this URL
        to upload the file directly to R2 — file bytes never pass through the
        FastAPI server.
        """
        if not object_key or not content_type or max_size <= 0:
            return Result.err(AppError.INVALID_ARGUMENT)

        try:
            params: dict[str, object] = {
                "Bucket": self._bucket,
                "Key": object_key,
                "ContentType": content_type,
            }
            # Best-effort size constraint for presigned PUT. S3 SigV4 signs the
            # exact Content-Length when provided; clients must match it. We also
            # enforce actual size server-side after upload (CreateIngestionJobsUseCase).
            if max_size and max_size > 0:
                params["ContentLength"] = int(max_size)
            url: str = await asyncio.to_thread(
                self._client.generate_presigned_url,
                "put_object",
                Params=params,
                ExpiresIn=self._presign_expiry,
            )
        except EndpointConnectionError as exc:
            logger.error("R2StorageAdapter.generate_presigned_upload_url: endpoint unreachable — %s", exc)
            return Result.err(AppError.STORAGE_UNAVAILABLE)
        except (ClientError, BotoCoreError) as exc:
            logger.error(
                "R2StorageAdapter.generate_presigned_upload_url: sign error key=%s — %s",
                object_key,
                exc,
            )
            return Result.err(AppError.STORAGE_ERROR)
        except OSError as exc:
            logger.exception("R2StorageAdapter.generate_presigned_upload_url: unexpected — %s", exc)
            return Result.err(AppError.STORAGE_ERROR)

        logger.debug(
            "R2StorageAdapter.generate_presigned_upload_url: key=%s content_type=%s",
            object_key,
            content_type,
        )
        return Result.ok(url)

    async def fetch_file(
        self,
        file_uri: str,
        *,
        stream: bool = False,
    ) -> Result[bytes | AsyncIterator[bytes], AppError]:
        """Return the object bytes — or an async byte stream (Phase 2 F4).

        ``stream=False`` materialises the object (bounded read, F-001 5.7).
        ``stream=True`` returns an async iterator of bounded chunks read via
        ``body.read`` in a thread so the event loop never blocks.  Existence
        errors (GetObject failure) and the configurable size cap are enforced
        BEFORE the iterator is returned; R2 reports ``ContentLength`` so the
        cap is pre-stream, never mid-stream.
        """
        if not file_uri:
            return Result.err(AppError.INVALID_ARGUMENT)

        key = self._extract_key(file_uri)
        if key is None:
            return Result.err(AppError.INVALID_ARGUMENT)

        try:
            response: dict = await asyncio.to_thread(
                self._client.get_object,
                Bucket=self._bucket,
                Key=key,
            )
        except ClientError as exc:
            code = _error_code(exc)
            if code in _NOT_FOUND_CODES:
                return Result.err(AppError.NOT_FOUND)
            logger.error("R2StorageAdapter.fetch_file: client error key=%s — %s", key, exc)
            return Result.err(AppError.STORAGE_ERROR)
        except EndpointConnectionError as exc:
            logger.error("R2StorageAdapter.fetch_file: endpoint unreachable — %s", exc)
            return Result.err(AppError.STORAGE_UNAVAILABLE)
        except BotoCoreError as exc:
            logger.error("R2StorageAdapter.fetch_file: boto core error — %s", exc)
            return Result.err(AppError.STORAGE_UNAVAILABLE)
        except OSError as exc:
            logger.exception("R2StorageAdapter.fetch_file: unexpected — %s", exc)
            return Result.err(AppError.STORAGE_ERROR)

        body = response.get("Body")
        if body is None:
            return Result.err(AppError.STORAGE_ERROR)

        if not stream:
            # F-001 (5.7): bounded read — refuse oversized objects instead of
            # materialising them entirely in memory.
            try:
                data: bytes = await asyncio.to_thread(
                    body.read,
                    (self._max_object_bytes + 1) if self._max_object_bytes > 0 else -1,
                )
            except ClientError as exc:
                code = _error_code(exc)
                if code in _NOT_FOUND_CODES:
                    return Result.err(AppError.NOT_FOUND)
                logger.error("R2StorageAdapter.fetch_file: read client error key=%s — %s", key, exc)
                return Result.err(AppError.STORAGE_ERROR)
            except (EndpointConnectionError, BotoCoreError) as exc:
                logger.error("R2StorageAdapter.fetch_file: read backend unreachable key=%s — %s", key, exc)
                return Result.err(AppError.STORAGE_UNAVAILABLE)
            except OSError as exc:
                logger.exception("R2StorageAdapter.fetch_file: unexpected read error — %s", exc)
                return Result.err(AppError.STORAGE_ERROR)
            if self._max_object_bytes > 0 and len(data) > self._max_object_bytes:
                logger.warning(
                    "R2StorageAdapter.fetch_file: object key=%s exceeds %d-byte cap — refusing.",
                    key,
                    self._max_object_bytes,
                )
                return Result.err(AppError.FILE_TOO_LARGE)
            logger.debug("R2StorageAdapter.fetch_file: fetched key=%s (%d bytes)", key, len(data))
            return Result.ok(data)

        # ── Streaming path (F4): bound the cap up-front when R2 reports it. ──
        content_length = response.get("ContentLength")
        if self._max_object_bytes > 0 and isinstance(content_length, int) and content_length > self._max_object_bytes:
            logger.warning(
                "R2StorageAdapter.fetch_file(stream): object key=%s is %d bytes, exceeds %d-byte cap — refusing.",
                key,
                content_length,
                self._max_object_bytes,
            )
            return Result.err(AppError.FILE_TOO_LARGE)

        chunk_size = 64 * 1024

        async def _chunks() -> AsyncIterator[bytes]:
            total = 0
            try:
                while True:
                    chunk: bytes = await asyncio.to_thread(body.read, chunk_size)
                    if not chunk:
                        break
                    total += len(chunk)
                    if self._max_object_bytes > 0 and total > self._max_object_bytes:
                        logger.warning(
                            "R2StorageAdapter.fetch_file(stream): object key=%s exceeds %d-byte cap mid-stream.",
                            key,
                            self._max_object_bytes,
                        )
                        raise RuntimeError("Storage object exceeds configured size cap.")
                    yield chunk
            except (ClientError, EndpointConnectionError, BotoCoreError, OSError) as exc:
                logger.error("R2StorageAdapter.fetch_file(stream): interrupted key=%s — %s", key, exc)
                raise

        logger.debug("R2StorageAdapter.fetch_file(stream): opening stream key=%s", key)
        return Result.ok(_chunks())

    async def get_file_size(self, file_uri: str) -> Result[int, AppError]:
        """Return the byte-size of the object via ``HeadObject`` (metadata only)."""
        if not file_uri:
            return Result.err(AppError.INVALID_ARGUMENT)

        key = self._extract_key(file_uri)
        if key is None:
            return Result.err(AppError.INVALID_ARGUMENT)

        try:
            head = await asyncio.to_thread(
                self._client.head_object,
                Bucket=self._bucket,
                Key=key,
            )
        except EndpointConnectionError as exc:
            logger.error("R2StorageAdapter.get_file_size: endpoint unreachable — %s", exc)
            return Result.err(AppError.STORAGE_UNAVAILABLE)
        except ClientError as exc:
            code = _error_code(exc)
            if code in _NOT_FOUND_CODES:
                return Result.err(AppError.NOT_FOUND)
            logger.error("R2StorageAdapter.get_file_size: client error key=%s — %s", key, exc)
            return Result.err(AppError.STORAGE_ERROR)
        except BotoCoreError as exc:
            logger.error("R2StorageAdapter.get_file_size: boto core error — %s", exc)
            return Result.err(AppError.STORAGE_UNAVAILABLE)
        except OSError as exc:
            logger.exception("R2StorageAdapter.get_file_size: unexpected — %s", exc)
            return Result.err(AppError.STORAGE_ERROR)

        size = int(head.get("ContentLength", 0))
        return Result.ok(size)

    # ──────────────────────────────────────────────────────────────────────
    # Internal helpers
    # ──────────────────────────────────────────────────────────────────────

    def _public_url_for(self, key: str) -> str:
        """Build the canonical handle for *key*.

        Uses the public base URL when configured; otherwise falls back to an
        ``r2://bucket/key`` handle (still resolvable by this adapter via
        ``get_public_url`` in presign mode).
        """
        if self._public_base:
            return f"{self._public_base}/{key}"
        return f"{_ALT_SCHEME}{self._bucket}/{key}"

    def _extract_key(self, handle: str) -> str | None:
        """Map a stored handle (public URL / r2:// / bare key) back to the object key."""
        if not handle:
            return None
        h = handle.strip()

        if self._public_base and h.startswith(self._public_base + "/"):
            return self._validate_key(h[len(self._public_base) + 1 :])

        alt_prefix = f"{_ALT_SCHEME}{self._bucket}/"
        if h.startswith(alt_prefix):
            return self._validate_key(h[len(alt_prefix) :])

        # Bare key fallback — accept only when it carries no URL scheme.
        if "://" not in h:
            return self._validate_key(h)

        return None

    @staticmethod
    def _validate_key(key: str) -> str | None:
        """Reject keys that escape the bucket root (F-001 / 5.7).

        A key containing a ``..`` path segment, ``//`` blobs, or a leading
        slash could address data outside ``prefix``; such keys are refused.
        """
        if not key or key.startswith("/"):
            return None
        if "//" in key:
            return None
        if ".." in key.split("/"):
            return None
        return key


# ── Module-level pure helpers ─────────────────────────────────────────────────


def _sanitize_extension(raw: str) -> str | None:
    """Return lowercase allow-listed extension or ``None``."""
    clean = raw.lstrip(".").lower().strip()
    if not clean or not clean.isalnum():
        return None
    if clean not in _ALLOWED_EXTENSIONS:
        return None
    return clean


def _error_code(exc: ClientError) -> str:
    """Extract the best-available error code string from a botocore ClientError."""
    response = getattr(exc, "response", {}) or {}
    error = response.get("Error", {}) or {}
    code = str(error.get("Code", "") or "")
    if code:
        return code
    status = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
    return str(status) if status is not None else ""


def _map_client_error_str(exc: ClientError, label: str, key: str) -> Result[str, AppError]:
    """Translate a botocore ``ClientError`` to an ``AppError`` (Result[str])."""
    code = _error_code(exc)
    if code in _NOT_FOUND_CODES:
        logger.error("R2StorageAdapter.%s: object not found key=%s", label, key)
        return Result.err(AppError.NOT_FOUND)
    logger.error("R2StorageAdapter.%s: client error key=%s code=%s — %s", label, key, code, exc)
    return Result.err(AppError.STORAGE_ERROR)
