"""infrastructure/adapters/local_storage_adapter.py.

────────────────────────────────────────────────────────────────────────────────
Infrastructure Adapter – Local Filesystem Storage.

BAYAN MIGRATION (Centralized Core — Step 2)
───────────────────────────────────────────
Conforms to the URL-first ``FileStoragePort`` by implementing
``get_public_url``.  This adapter is a development / single-host fallback:
``save_file`` keeps returning a ``local://`` handle, and ``get_public_url``
returns that handle unchanged.  NOTE: a ``local://`` handle is NOT directly
web-fetchable by Web/Mobile clients — production uses ``R2StorageAdapter``,
which returns real HTTPS URLs.  Select the backend via ``STORAGE_BACKEND``.
"""

from __future__ import annotations

import asyncio
import logging
import os
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Final, cast
from urllib.parse import quote

import aiofiles

from application.ports.external.file_storage_port import FileStoragePort
from shared.errors import AppError
from shared.result import Result

logger = logging.getLogger(__name__)

# ── Constants ─────────────────────────────────────────────────────────────────

_URI_SCHEME: Final[str] = "local://"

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

_ENOSPC: Final[int] = 28
_EROFS: Final[int] = 30


class LocalStorageAdapter(FileStoragePort):
    """Async local-filesystem storage adapter.

    Parameters
    ----------
    ──────────
    base_path:
        Absolute path to the root directory where files will be stored.
        Created on first use if it does not exist.

    """

    def __init__(self, base_path: str | Path) -> None:
        """Initialize the local storage adapter."""
        self._base: Path = Path(base_path).resolve()
        self._base.mkdir(parents=True, exist_ok=True)
        logger.info("LocalStorageAdapter: base_path=%s", self._base)

    # ──────────────────────────────────────────────────────────────────────
    # FileStoragePort implementation
    # ──────────────────────────────────────────────────────────────────────

    async def save_file(
        self,
        file_data: bytes,
        extension: str,
        object_key: str | None = None,
    ) -> Result[str, AppError]:
        """Write *file_data* to disk and return an opaque ``local://`` URI."""
        if not file_data:
            return Result.err(AppError.INVALID_ARGUMENT)

        from config.settings import get_settings

        _max_bytes = get_settings().MAX_UPLOAD_BYTES
        if len(file_data) > _max_bytes:
            logger.warning(
                "LocalStorageAdapter.save_file: file too large (%d > %d bytes)",
                len(file_data),
                _max_bytes,
            )
            return Result.err(AppError.INVALID_INPUT)

        if object_key is not None:
            target: Path = (self._base / object_key.lstrip("/")).resolve()
            if not str(target).startswith(str(self._base.resolve())):
                logger.error(
                    "LocalStorageAdapter.save_file: path traversal in object_key=%r resolved=%s",
                    object_key,
                    target,
                )
                return Result.err(AppError.INVALID_ARGUMENT)
            target.parent.mkdir(parents=True, exist_ok=True)
        else:
            clean_ext = _sanitize_extension(extension)
            if clean_ext is None:
                logger.warning("LocalStorageAdapter.save_file: rejected extension=%r", extension)
                return Result.err(AppError.INVALID_ARGUMENT)
            if not _check_mime_signature(file_data, clean_ext):
                logger.warning(
                    "LocalStorageAdapter.save_file: MIME mismatch for extension=%r (%d bytes)",
                    clean_ext,
                    len(file_data),
                )
                return Result.err(AppError.INVALID_INPUT)
            target = self._base / f"{uuid.uuid4().hex}.{clean_ext}"

        if not _is_within_base(target, self._base):
            logger.error("LocalStorageAdapter.save_file: traversal guard triggered path=%s", target)
            return Result.err(AppError.INVALID_ARGUMENT)

        try:
            async with aiofiles.open(target, "wb") as fh:
                await fh.write(file_data)
        except OSError as exc:
            return _map_os_error_str(exc, "save_file", target)
        except Exception as exc:
            logger.exception("LocalStorageAdapter.save_file: unexpected — %s", exc)
            return Result.err(AppError.STORAGE_ERROR)

        uri = _path_to_uri(target)
        logger.debug("LocalStorageAdapter.save_file: stored %s (%d bytes)", uri, len(file_data))
        return Result.ok(uri)

    async def get_public_url(self, file_uri: str) -> Result[str, AppError]:
        """Return a resolvable URL for *file_uri*.

        BAYAN MIGRATION: implements the URL-first contract.  In local mode the
        stored handle is already the canonical reference, so this validates the
        handle (scheme + traversal guard) and returns it unchanged.  This is a
        development convenience only — the ``local://`` handle is not fetchable
        over HTTP; production resolves real URLs via ``R2StorageAdapter``.
        """
        if not file_uri:
            return Result.err(AppError.INVALID_ARGUMENT)

        path_result = self._resolve_uri(file_uri)
        if path_result.is_err():
            return Result.err(path_result.unwrap_err())

        return Result.ok(file_uri)

    async def delete_file(self, file_uri: str) -> Result[None, AppError]:
        """Remove the file identified by *file_uri*.

        Idempotent: returns ``Ok(None)`` when the file is already absent.

        PHASE 10 FIX (C-2):
        ``aiofiles.os.remove`` was flagged as a blocking syscall inside an
        async coroutine by the audit's ``detect_async_blocking`` check.
        Replaced with ``asyncio.to_thread(os.remove, target)`` — the
        idiomatic stdlib approach that explicitly offloads to a thread pool
        without any ambiguity about blocking behaviour.

        PHASE 10 FIX (Mypy):
        ``_resolve_uri`` returns ``Result[Path, AppError]``.  Returning that
        object directly from a ``Result[None, AppError]`` method causes a type
        mismatch.  Fixed by extracting the error and re-wrapping it.
        """
        if not file_uri:
            return Result.err(AppError.INVALID_ARGUMENT)

        path_result = self._resolve_uri(file_uri)
        if path_result.is_err():
            # Re-wrap the error so the return type is Result[None, AppError].
            return Result.err(path_result.unwrap_err())

        target: Path = path_result.unwrap()

        try:
            await asyncio.to_thread(os.remove, target)
        except FileNotFoundError:
            logger.debug("LocalStorageAdapter.delete_file: already absent — %s", target)
            return Result.ok(None)
        except OSError as exc:
            return _map_os_error(exc, "delete_file", target)
        except Exception as exc:
            logger.exception("LocalStorageAdapter.delete_file: unexpected — %s", exc)
            return Result.err(AppError.STORAGE_ERROR)

        logger.debug("LocalStorageAdapter.delete_file: removed %s", target)
        return Result.ok(None)

    async def generate_presigned_upload_url(
        self,
        object_key: str,
        content_type: str,
        max_size: int,
    ) -> Result[str, AppError]:
        """Return a local backend upload URL for browser-based direct upload.

        In local mode there is no R2 presigner, so a PUT-capable endpoint on
        this same API server acts as the upload target (see
        ``presentation/api/routers/local_storage_router.py``, registered only
        when ``STORAGE_BACKEND=local``).  ``LOCAL_API_BASE_URL`` overrides the
        default ``http://localhost:8000`` (useful when the API is on another
        host/port).  File bytes flow through the FastAPI server in this mode.
        """
        if not object_key or not content_type or max_size <= 0:
            return Result.err(AppError.INVALID_ARGUMENT)

        base = os.environ.get("LOCAL_API_BASE_URL") or "http://localhost:8000"
        url = f"{base.rstrip('/')}/api/v1/internal/storage/upload/{quote(object_key, safe='/')}"

        logger.debug(
            "LocalStorageAdapter.generate_presigned_upload_url: key=%s content_type=%s",
            object_key,
            content_type,
        )
        return Result.ok(url)

    async def download_to_path(
        self,
        file_uri: str,
        local_path: str,
    ) -> Result[None, AppError]:
        """Download the file identified by *file_uri* to *local_path*."""
        size_result = await self.get_file_size(file_uri)
        if size_result.is_err():
            return Result.err(size_result.unwrap_err())

        from config.settings import get_settings

        _max_bytes = get_settings().MAX_UPLOAD_BYTES
        if size_result.unwrap() > _max_bytes:
            logger.warning(
                "LocalStorageAdapter.download_to_path: file exceeds %d-byte cap — refusing.",
                _max_bytes,
            )
            return Result.err(AppError.FILE_TOO_LARGE)

        path_result = self._resolve_uri(file_uri)
        if path_result.is_err():
            return Result.err(path_result.unwrap_err())
        source: Path = path_result.unwrap()

        import shutil

        try:
            await asyncio.to_thread(shutil.copy2, source, local_path)
        except OSError as exc:
            logger.exception("LocalStorageAdapter.download_to_path: failed — %s", exc)
            return Result.err(AppError.STORAGE_ERROR)
        return Result.ok(None)

    async def fetch_file(
        self,
        file_uri: str,
        *,
        stream: bool = False,
    ) -> Result[bytes | AsyncIterator[bytes], AppError]:
        """Return the raw bytes — or an async byte stream — of a stored file.

        P1-3: used by the entitled-download storage proxy to stream object
        bytes to an authenticated caller who holds a valid signed token.
        Phase 2 F4: ``stream=True`` yields bounded chunks so large objects are
        never materialised in memory.  Existence + size-cap errors are surfaced
        BEFORE the iterator is returned (via ``os.stat``), so the caller can
        fail without sending response headers or consuming quota.
        """
        if not file_uri:
            return Result.err(AppError.INVALID_ARGUMENT)

        path_result = self._resolve_uri(file_uri)
        if path_result.is_err():
            return Result.err(path_result.unwrap_err())

        target: Path = path_result.unwrap()
        from config.settings import get_settings

        _max_bytes = get_settings().MAX_UPLOAD_BYTES
        if stream:
            return await self._open_stream(target, _max_bytes)

        try:
            async with aiofiles.open(target, "rb") as fh:
                # F-001 (5.7): bounded read — never materialise an oversized
                # object fully into memory.
                data: bytes = await fh.read(_max_bytes + 1)
        except FileNotFoundError:
            return Result.err(AppError.NOT_FOUND)
        except OSError as exc:
            return cast(
                "Result[bytes | AsyncIterator[bytes], AppError]",
                _map_os_error_bytes(exc, "fetch_file", target),
            )
        except Exception as exc:
            logger.exception("LocalStorageAdapter.fetch_file: unexpected — %s", exc)
            return Result.err(AppError.STORAGE_ERROR)

        if len(data) > _max_bytes:
            logger.warning(
                "LocalStorageAdapter.fetch_file: file exceeds %d-byte cap — refusing.",
                _max_bytes,
            )
            return Result.err(AppError.FILE_TOO_LARGE)

        return Result.ok(cast("bytes | AsyncIterator[bytes]", data))

    async def _open_stream(self, target: Path, max_bytes: int) -> Result[bytes | AsyncIterator[bytes], AppError]:
        """Open *target* and return an async chunk iterator (F4).

        Validates existence and the size cap up-front so the returned iterator
        can never fail on the *first* chunk for a missing/oversized object.
        """
        try:
            stat = await asyncio.to_thread(os.stat, target)
            size: int = stat.st_size
        except FileNotFoundError:
            return Result.err(AppError.NOT_FOUND)
        except OSError as exc:
            return cast(
                "Result[bytes | AsyncIterator[bytes], AppError]",
                _map_os_error_bytes(exc, "fetch_file", target),
            )

        if size > max_bytes:
            logger.warning(
                "LocalStorageAdapter.fetch_file(stream): file exceeds %d-byte cap — refusing.",
                max_bytes,
            )
            return Result.err(AppError.FILE_TOO_LARGE)

        chunk_size = 64 * 1024

        async def _chunks() -> AsyncIterator[bytes]:
            try:
                async with aiofiles.open(target, "rb") as fh:
                    while True:
                        chunk = await fh.read(chunk_size)
                        if not chunk:
                            break
                        yield chunk
            except OSError as exc:
                logger.exception("LocalStorageAdapter.fetch_file stream: read failed — %s", exc)
                raise

        return Result.ok(cast("bytes | AsyncIterator[bytes]", _chunks()))

    async def get_file_size(self, file_uri: str) -> Result[int, AppError]:
        """Return the byte-size of the file via ``os.stat`` (metadata only).

        PHASE 10: uses ``asyncio.to_thread(os.stat, target)`` for consistency
        with the fixed ``delete_file`` pattern.

        PHASE 10 FIX (Mypy):
        ``_resolve_uri`` returns ``Result[Path, AppError]``.  Returning that
        object directly from a ``Result[int, AppError]`` method causes a type
        mismatch.  Fixed by extracting the error and re-wrapping it.
        """
        if not file_uri:
            return Result.err(AppError.INVALID_ARGUMENT)

        path_result = self._resolve_uri(file_uri)
        if path_result.is_err():
            # Re-wrap the error so the return type is Result[int, AppError].
            return Result.err(path_result.unwrap_err())

        target: Path = path_result.unwrap()

        try:
            stat = await asyncio.to_thread(os.stat, target)
        except FileNotFoundError:
            return Result.err(AppError.NOT_FOUND)
        except OSError as exc:
            return _map_os_error_int(exc, "get_file_size", target)
        except Exception as exc:
            logger.exception("LocalStorageAdapter.get_file_size: unexpected — %s", exc)
            return Result.err(AppError.STORAGE_ERROR)

        return Result.ok(stat.st_size)

    # ──────────────────────────────────────────────────────────────────────
    # Internal helpers
    # ──────────────────────────────────────────────────────────────────────

    def _resolve_uri(self, file_uri: str) -> Result[Path, AppError]:
        """Parse *file_uri*, strip scheme, resolve path, verify within base."""
        if not file_uri.startswith(_URI_SCHEME):
            logger.warning("LocalStorageAdapter: URI scheme mismatch — %r", file_uri)
            return Result.err(AppError.INVALID_ARGUMENT)

        raw_path = file_uri[len(_URI_SCHEME) :]
        try:
            candidate = Path(raw_path).resolve()
        except (ValueError, OSError) as exc:
            logger.warning("LocalStorageAdapter: cannot resolve URI path=%r — %s", raw_path, exc)
            return Result.err(AppError.INVALID_ARGUMENT)

        if not _is_within_base(candidate, self._base):
            logger.warning("LocalStorageAdapter: path traversal detected — resolved=%s base=%s", candidate, self._base)
            return Result.err(AppError.INVALID_ARGUMENT)

        return Result.ok(candidate)


# ── Phase 1: MIME signature map (content-based, not filename) ──────────────

_MIME_SIGNATURES: dict[str, set[tuple[int, bytes]]] = {
    "pdf": {(5, b"%PDF-")},
    "epub": {(0, b"PK\x03\x04"), (0, b"PK\x03\x06"), (0, b"PK\x03\x08")},
    "zip": {(0, b"PK\x03\x04")},
    "txt": set(),
    "djvu": {(0, b"AT&TFORM"), (0, b"FORM")},
    "fb2": {(0, b"<?xml "), (0, b"<FictionBook")},
    "mobi": {(0, b"BOOKMOBI"), (0, b"TEXtREA")},
    "png": {(0, b"\x89PNG\r\n\x1a\n")},
    "jpg": {(0, b"\xff\xd8")},
    "jpeg": {(0, b"\xff\xd8")},
    "webp": {(0, b"RIFF"), (8, b"WEBP")},
    "gif": {(0, b"GIF87a"), (0, b"GIF89a")},
}


def _check_mime_signature(data: bytes, extension: str) -> bool:
    """Return ``True`` if *data* starts with a known signature for *extension*.

    Content-based MIME sniff (not filename-based).  Extensions not in the
    signature map (e.g. ``azw``, ``azw3``, ``cbr``, ``cbz``, ``docx``) are
    accepted without signature check — they are rare and hard to fingerprint
    unambiguously without ``python-magic`` or similar.
    """
    sigs = _MIME_SIGNATURES.get(extension)
    if sigs is None:
        return True
    if not sigs:
        return True
    return any(data[offset : offset + len(sig)] == sig for offset, sig in sigs)


# ── Module-level pure helpers ─────────────────────────────────────────────────


def _sanitize_extension(raw: str) -> str | None:
    """Return lowercase allow-listed extension or ``None``."""
    clean = raw.lstrip(".").lower().strip()
    if not clean or not clean.isalnum():
        return None
    if clean not in _ALLOWED_EXTENSIONS:
        return None
    return clean


def _is_within_base(path: Path, base: Path) -> bool:
    """Return ``True`` iff *path* is equal to or a descendant of *base*.

    Both paths are resolved first so ``..`` segments are normalised away.
    """
    resolved = path.resolve()
    resolved_base = base.resolve()
    try:
        resolved.relative_to(resolved_base)
        return True
    except ValueError:
        return False


def _path_to_uri(path: Path) -> str:
    """Convert an absolute ``Path`` to a ``local://`` URI."""
    return f"{_URI_SCHEME}{path}"


def _map_os_error(exc: OSError, label: str, path: Path) -> Result[None, AppError]:
    """Translate an ``OSError`` to the appropriate ``AppError`` (Result[None])."""
    errno_val = getattr(exc, "errno", None)
    if errno_val in (_ENOSPC, _EROFS):
        logger.error(
            "LocalStorageAdapter.%s: storage unavailable errno=%s path=%s — %s",
            label,
            errno_val,
            path,
            exc,
        )
        return Result.err(AppError.STORAGE_UNAVAILABLE)
    if isinstance(exc, PermissionError):
        logger.error(
            "LocalStorageAdapter.%s: permission denied path=%s — %s",
            label,
            path,
            exc,
        )
        return Result.err(AppError.STORAGE_UNAVAILABLE)
    logger.error("LocalStorageAdapter.%s: OS error path=%s — %s", label, path, exc)
    return Result.err(AppError.STORAGE_ERROR)


def _map_os_error_str(exc: OSError, label: str, path: Path) -> Result[str, AppError]:
    """Translate an ``OSError`` to the appropriate ``AppError`` (Result[str])."""
    errno_val = getattr(exc, "errno", None)
    if errno_val in (_ENOSPC, _EROFS):
        logger.error(
            "LocalStorageAdapter.%s: storage unavailable errno=%s path=%s — %s",
            label,
            errno_val,
            path,
            exc,
        )
        return Result.err(AppError.STORAGE_UNAVAILABLE)
    if isinstance(exc, PermissionError):
        logger.error(
            "LocalStorageAdapter.%s: permission denied path=%s — %s",
            label,
            path,
            exc,
        )
        return Result.err(AppError.STORAGE_UNAVAILABLE)
    logger.error("LocalStorageAdapter.%s: OS error path=%s — %s", label, path, exc)
    return Result.err(AppError.STORAGE_ERROR)


def _map_os_error_bytes(exc: OSError, label: str, path: Path) -> Result[bytes, AppError]:
    """Translate an ``OSError`` to the appropriate ``AppError`` (Result[bytes])."""
    if isinstance(exc, PermissionError):
        logger.error(
            "LocalStorageAdapter.%s: permission denied path=%s — %s",
            label,
            path,
            exc,
        )
        return Result.err(AppError.STORAGE_UNAVAILABLE)
    logger.error("LocalStorageAdapter.%s: OS error path=%s — %s", label, path, exc)
    return Result.err(AppError.STORAGE_ERROR)


def _map_os_error_int(exc: OSError, label: str, path: Path) -> Result[int, AppError]:
    """Translate an ``OSError`` to the appropriate ``AppError`` (Result[int])."""
    errno_val = getattr(exc, "errno", None)
    if errno_val in (_ENOSPC, _EROFS):
        logger.error(
            "LocalStorageAdapter.%s: storage unavailable errno=%s path=%s — %s",
            label,
            errno_val,
            path,
            exc,
        )
        return Result.err(AppError.STORAGE_UNAVAILABLE)
    if isinstance(exc, PermissionError):
        logger.error(
            "LocalStorageAdapter.%s: permission denied path=%s — %s",
            label,
            path,
            exc,
        )
        return Result.err(AppError.STORAGE_UNAVAILABLE)
    logger.error("LocalStorageAdapter.%s: OS error path=%s — %s", label, path, exc)
    return Result.err(AppError.STORAGE_ERROR)
