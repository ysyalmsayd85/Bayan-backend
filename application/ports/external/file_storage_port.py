"""Outbound Port — File Storage Gateway.

application/ports/external/file_storage_port.py
──────────────────────────────────────────────────────────────────────────────

Defines the *pure interface* that any file-storage adapter must
satisfy.  No implementation details leak into this module: no
``os``, no ``shutil``, no ``boto3``, no ``pathlib`` I/O — only the
contract.

Adapters live in ``infrastructure/adapters/`` and may target:
  * Local filesystem  (``LocalStorageAdapter``)
  * AWS S3 / S3-compatible stores (``S3FileStorageAdapter``)
  * Cloudflare R2 object storage  (``R2StorageAdapter``)

BAYAN MIGRATION (Centralized Core — Step 1)
───────────────────────────────────────────
The storage contract is now **URL-first**.  ``save_file`` returns a
universal, publicly-resolvable HTTPS URL (the value persisted in
``Book.file_url``) instead of an internal opaque scheme such as
``local://`` or ``tg://``.  This is what lets Web, Mobile, and Telegram
clients all download identically with no Telegram dependency.

A new method, ``get_public_url``, is added so callers can (re)derive a
fetchable URL from a stored handle — for public buckets it typically
returns the input unchanged; for private buckets the adapter issues a
short-lived presigned URL.

``delete_file`` and ``get_file_size`` continue to accept the same handle
that ``save_file`` returned (now an HTTPS URL); the adapter is responsible
for mapping that handle back to its internal object key.

Phase 4 status
──────────────
* No critical / medium / low defects flagged for this file in the
  audit.  Failure docstrings normalised to reference concrete
  ``AppError`` values consistent with Phase 0
  (``STORAGE_UNAVAILABLE``, ``STORAGE_ERROR``, ``INVALID_INPUT``,
  ``NOT_FOUND``, ``INTERNAL``) — both ``STORAGE_UNAVAILABLE`` and
  ``STORAGE_ERROR`` are the variants explicitly added in Phase 0.

Design decisions
────────────────
``save_file`` accepts raw ``bytes`` and an ``extension`` hint.  The
adapter is responsible for generating a collision-resistant object key
(UUID4 + ext), choosing the storage backend, and returning the canonical
HTTPS URL.  Use-cases treat that URL as an opaque handle for
``delete_file`` / ``get_file_size`` — they never parse or construct it
manually.

Canonical URL examples (adapter-dependent):

    ``"https://files.bayan.app/books/3f2a1b.epub"``  (R2 public/CDN)
    ``"http://localhost:9000/bayan/books/3f2a1b.pdf"`` (local/MinIO dev)

This opacity allows swapping adapters without changing any use-case code.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol, runtime_checkable

from shared.errors import AppError
from shared.result import Result

__all__ = ["FileStoragePort"]


@runtime_checkable
class FileStoragePort(Protocol):
    """Outbound port for persistent binary file storage.

    Implementations
    ───────────────
    ``infrastructure.adapters.r2_storage_adapter.R2StorageAdapter``
        Production adapter backed by Cloudflare R2 (S3-compatible).
        Returns universal HTTPS URLs persisted in ``Book.file_url``.

    ``infrastructure.adapters.local_storage_adapter.LocalStorageAdapter``
        Writes files to a configured local directory.  Suitable for
        single-host deployments and local development.

    ``tests.fakes.fake_file_storage.FakeFileStorageAdapter``
        In-memory ``dict[str, bytes]`` store used in unit and
        integration tests — zero I/O, fully deterministic.
    """

    # ──────────────────────────────────────────────────────────────────────
    # Write
    # ──────────────────────────────────────────────────────────────────────

    async def save_file(
        self,
        file_data: bytes,
        extension: str,
        object_key: str | None = None,
    ) -> Result[str, AppError]:
        """Persist *file_data* and return its canonical public URL.

        Parameters
        ----------
        ──────────
        file_data:
            Raw binary content to store.  Must be non-empty; adapters
            MUST surface ``AppError.INVALID_INPUT`` wrapped in ``Err``
            for empty payloads.
        extension:
            Lowercase file-format hint without a leading dot, e.g.
            ``"epub"``, ``"pdf"``, ``"mobi"``.  The adapter appends
            this to the generated object key.  Must be a non-empty
            alphanumeric string (adapters validate and reject unknown
            or unsafe extensions).
        object_key:
            Optional explicit object key to use.  When provided the
            adapter uses this key instead of generating one; when
            ``None`` the adapter generates a collison-resistant key.

        Returns
        -------
        ───────
        ``Ok(str)``
            The canonical, publicly-resolvable HTTPS URL of the stored
            object — the exact value to persist in ``Book.file_url``.
            Use-cases MUST treat this as an opaque handle: never parse
            or construct it manually.

            The URL must be:

            * Stable — resolvable until ``delete_file`` is called.
            * Unique — a fresh key/URL is generated for every
              ``save_file`` call even when *file_data* is identical.
            * Portable — any adapter instance pointing at the same
              backend (e.g. same R2 bucket) can resolve and delete it.

        ``Err(AppError)``
            - ``AppError.INVALID_INPUT``      — *file_data* empty or
              *extension* invalid / unsafe (path-traversal attempt,
              executable extension, etc.).
            - ``AppError.STORAGE_UNAVAILABLE``— backend unreachable
              (disk full, R2 credentials expired, network failure).
            - ``AppError.STORAGE_ERROR``      — unexpected backend
              error (permissions, bucket policy, etc.).
            - ``AppError.INTERNAL``           — unexpected,
              non-retryable failure.

        Notes
        -----
        ─────
        Adapters are solely responsible for:

        * Generating collision-resistant object keys (UUID4 recommended).
        * Organising prefix structures within the backend (e.g. books/).
        * Applying any configured encryption-at-rest.

        Use-cases must persist the returned URL in the ``Book`` aggregate
        (``Book.file_url``) immediately after a successful call so it can
        be referenced for download, deletion, or size queries later.

        """
        ...

    # ──────────────────────────────────────────────────────────────────────
    # Read (public URL resolution)
    # ──────────────────────────────────────────────────────────────────────

    async def get_public_url(
        self,
        file_uri: str,
    ) -> Result[str, AppError]:
        """Return a fetchable public URL for a previously stored handle.

        BAYAN MIGRATION: added so presentation layers (Web/Mobile/Telegram)
        can obtain a download link without any storage-internal knowledge.

        Parameters
        ----------
        ──────────
        file_uri:
            Handle previously returned by ``save_file`` (an HTTPS URL).

        Returns
        -------
        ───────
        ``Ok(str)``
            A fetchable URL.

            * Public-bucket mode — typically the same URL, returned
              unchanged after validation.
            * Private-bucket mode — a freshly issued, short-lived
              presigned URL (expiry from ``Settings.R2_PRESIGN_EXPIRY``).

        ``Err(AppError)``
            - ``AppError.INVALID_INPUT``      — *file_uri* empty or
              not recognised by this adapter.
            - ``AppError.NOT_FOUND``          — handle references an
              object that does not exist in the backend.
            - ``AppError.STORAGE_UNAVAILABLE``— backend unreachable.
            - ``AppError.STORAGE_ERROR``      — unexpected backend error.
            - ``AppError.INTERNAL``           — unexpected,
              non-retryable failure.

        Notes
        -----
        ─────
        This method MUST NOT download object bytes; it operates purely on
        metadata / signing.  It is idempotent and side-effect free.

        """
        ...

    # ──────────────────────────────────────────────────────────────────────
    # Delete
    # ──────────────────────────────────────────────────────────────────────

    async def delete_file(
        self,
        file_uri: str,
    ) -> Result[None, AppError]:
        """Remove the file identified by *file_uri* from the backend.

        Parameters
        ----------
        ──────────
        file_uri:
            Handle previously returned by ``save_file`` (an HTTPS URL).

        Returns
        -------
        ───────
        ``Ok(None)``
            File deleted **or** file was already absent.  Deletion is
            idempotent: a missing file is *not* an error — callers
            rely on this guarantee to implement safe cleanup pipelines
            without defensive pre-existence checks.

        ``Err(AppError)``
            - ``AppError.INVALID_INPUT``      — *file_uri* empty,
              malformed, or fails the adapter's validation.
            - ``AppError.STORAGE_UNAVAILABLE``— backend unreachable.
            - ``AppError.STORAGE_ERROR``      — unexpected backend
              error.
            - ``AppError.INTERNAL``           — unexpected,
              non-retryable failure.

        Notes
        -----
        ─────
        Adapters MUST silently succeed when the target object does
        not exist (idempotency contract).  If the backend returns a
        "not found" response, the adapter SHOULD translate it to
        ``Ok(None)``.

        """
        ...

    # ──────────────────────────────────────────────────────────────────────
    # Introspection
    # ──────────────────────────────────────────────────────────────────────

    # ──────────────────────────────────────────────────────────────────────
    # Presigned Upload URL (Bulk Ingestion)
    # ──────────────────────────────────────────────────────────────────────

    async def generate_presigned_upload_url(
        self,
        object_key: str,
        content_type: str,
        max_size: int,
    ) -> Result[str, AppError]:
        """Return a presigned PUT URL for browser-based direct upload to R2.

        Parameters
        ----------
        ──────────
        object_key:
            Full object key (path) within the bucket, e.g.
            ``books/incoming/<uuid>/<sanitized_filename>``.
        content_type:
            MIME type of the file being uploaded.
        max_size:
            Maximum allowed file size in bytes.

        Returns
        -------
        ───────
        ``Ok(str)``
            A presigned PUT URL the client can use to upload the file
            directly to R2 (expires in 1 hour).

        ``Err(AppError)``
            - ``AppError.INVALID_INPUT``       — empty or malformed arguments.
            - ``AppError.STORAGE_UNAVAILABLE`` — backend unreachable.
            - ``AppError.STORAGE_ERROR``       — unexpected backend error.
            - ``AppError.INTERNAL``            — unexpected failure.

        Notes
        -----
        ─────
        This method does NOT upload any bytes — it only generates a signed
        URL.  The actual upload is performed by the client (browser/mobile).
        File bytes NEVER route through the FastAPI server.

        """
        ...

    async def download_to_path(
        self,
        file_uri: str,
        local_path: str,
    ) -> Result[None, AppError]:
        """Download the file identified by *file_uri* to a local path.

        Parameters
        ----------
        ──────────
        file_uri:
            Handle previously returned by ``save_file`` or a raw object key.
        local_path:
            Absolute filesystem path to write the downloaded content to.
            Parent directories MUST already exist.

        Returns
        -------
        ───────
        ``Ok(None)``
            File downloaded and written to *local_path*.

        ``Err(AppError)``
            - ``AppError.INVALID_INPUT``      — *file_uri* empty or
              malformed.
            - ``AppError.NOT_FOUND``          — *file_uri* references
              a file that does not exist.
            - ``AppError.STORAGE_UNAVAILABLE``— backend unreachable.
            - ``AppError.STORAGE_ERROR``      — unexpected backend
              error.
            - ``AppError.INTERNAL``           — unexpected,
              non-retryable failure.

        """
        ...

    async def fetch_file(
        self,
        file_uri: str,
        *,
        stream: bool = False,
    ) -> Result[bytes | AsyncIterator[bytes], AppError]:
        """Return the raw bytes (or a byte stream) of a previously stored file.

        BAYAN P1-3: added so the presentation layer can enforce *entitled,
        expiring downloads* through a server-side storage proxy.  Instead of
        handing a public/presigned URL straight to the client, the API verifies
        a signed per-user download token and then proxies the object bytes
        through this method.  This is the only path by which object bytes cross
        the API boundary for entitled downloads.

        Phase 2 F4: ``stream=True`` returns an **async iterator of byte
        chunks** so large objects are streamed to the client without being
        materialised in memory.  Streaming is the recommended path for the
        storage proxy; ``stream=False`` retains the existing materialised
        ``bytes`` behaviour.

        Parameters
        ----------
        ──────────
        file_uri:
            Handle previously returned by ``save_file`` (an HTTPS URL / handle).
        stream:
            When ``True``, return ``Ok(AsyncIterator[bytes])`` yielding the
            object in bounded chunks.  When ``False``, return the full object
            as ``Ok(bytes)``.  Either way, existence / size-cap errors are
            surfaced BEFORE the iterator is returned (never mid-stream), so
            callers can fail without consuming quota or sending response
            headers.

        Returns
        -------
        ───────
        ``Ok(bytes | AsyncIterator[bytes])``
            The full object content (byte-for-byte), or an async iterator of
            chunks that yields the same content.

        ``Err(AppError)``
            - ``AppError.INVALID_ARGUMENT`` — *file_uri* empty or malformed.
            - ``AppError.NOT_FOUND``        — object does not exist.
            - ``AppError.FILE_TOO_LARGE``   — object exceeds the configured cap
              (evaluated before streaming starts).
            - ``AppError.STORAGE_UNAVAILABLE`` — backend unreachable.
            - ``AppError.STORAGE_ERROR``    — unexpected backend error.
            - ``AppError.INTERNAL``         — unexpected, non-retryable failure.

        Notes
        -----
        ─────
        Adapters MUST enforce the size cap *before* returning an iterator so
        the proxy never begins streaming an oversized object.  A mid-stream
        network failure is the caller's concern (quota already consumed);
        object-existence failures must never be deferred into the stream.
        """
        ...

    async def get_file_size(
        self,
        file_uri: str,
    ) -> Result[int, AppError]:
        """Return the byte-size of the file identified by *file_uri*.

        Parameters
        ----------
        ──────────
        file_uri:
            Handle previously returned by ``save_file`` (an HTTPS URL).

        Returns
        -------
        ───────
        ``Ok(int)``
            Exact byte-count of the stored file (≥ 1).

        ``Err(AppError)``
            - ``AppError.INVALID_INPUT``      — *file_uri* empty or
              malformed.
            - ``AppError.NOT_FOUND``          — *file_uri* references
              a file that does not exist in the backend.  Distinct
              from the idempotent ``delete_file`` semantic — here
              absence is an error because the caller explicitly
              expects the file to exist.
            - ``AppError.STORAGE_UNAVAILABLE``— backend unreachable.
            - ``AppError.STORAGE_ERROR``      — unexpected backend
              error.
            - ``AppError.INTERNAL``           — unexpected,
              non-retryable failure.

        Notes
        -----
        ─────
        Adapters MUST perform a *metadata-only* query where possible
        (e.g. S3/R2 ``HeadObject``, ``os.stat``) to avoid downloading
        file content.

        """
        ...
