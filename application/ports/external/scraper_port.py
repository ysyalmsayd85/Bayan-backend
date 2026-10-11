"""Outbound Port — Book Scraper / Catalogue Gateway.

application/ports/external/scraper_port.py
──────────────────────────────────────────────────────────────────────────────

Defines the *pure interface* that any book-scraping adapter must
satisfy.  Implementations live in ``infrastructure/adapters/`` and may
target different upstream sources (Library Genesis, Anna's Archive,
Z-Library, etc.).

Phase 4 changes
───────────────
* 🟡 Fixed missing generic parameter on ``search_books`` (audit line
  68): now typed as ``list[ScraperResult]`` where
  ``ScraperResult = dict[str, Any]`` so Mypy --strict no longer flags
  a bare ``dict``.
* Failure docstrings normalised to reference concrete ``AppError``
  values consistent with Phase 0 (``UNAVAILABLE``, ``RATE_LIMITED``,
  ``PARSE_ERROR``, ``NOT_FOUND``, ``INVALID_INPUT``,
  ``EXTERNAL_ERROR``, ``INTERNAL``).

Design decisions
────────────────
``search_books`` returns ``list[ScraperResult]`` (raw metadata dicts)
rather than ``list[Book]`` domain entities.  This is intentional:

  1. Different scrapers return heterogeneous schemas.  Normalisation
     is the responsibility of the *use-case* layer
     (``ParseBookMetadata`` service), not the port.
  2. Keeps this interface maximally stable — new scraper fields don't
     force domain-model migrations.
  3. Use-cases can apply validation / mapping once, in one place,
     regardless of which adapter is wired.

``download_book`` returns raw ``bytes``.  The use-case layer is
responsible for writing to storage, computing checksums, and
updating the ``Book`` aggregate.

Change log
──────────
Phase 2 (Context-Aware Harvester):
  ``search_books`` gained a ``language`` keyword argument (ISO 639-1,
  default ``"ar"``) so callers can signal which language edition
  they need.  Adapters are responsible for applying the filter —
  either via an upstream query parameter or by post-filtering parsed
  rows in Python.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from shared.errors import AppError
from shared.result import Result

__all__ = ["ScraperPort", "ScraperResult"]


# ── Type alias ────────────────────────────────────────────────────────────────
#
# A single raw metadata row returned by a scraper.  Keys are stable
# strings; values are heterogeneous (str, int, None, …) so ``Any`` is
# the precise value type.  Resolves the audit's "missing generics"
# finding at line 68.
ScraperResult = dict[str, Any]


@runtime_checkable
class ScraperPort(Protocol):
    """Outbound port for external book-catalogue and download operations.

    Implementations
    ───────────────
    ``infrastructure.adapters.libgen_adapter.LibgenAdapter``
        Adapter targeting the Library Genesis HTML search interface.

    ``infrastructure.adapters.annas_archive_adapter.AnnasArchiveAdapter``
        Adapter targeting Anna's Archive search endpoint.

    ``infrastructure.adapters.scraper_adapter.ScraperAdapter``
        Unified facade combining Libgen (primary) and Anna's Archive
        (fallback).  This is the adapter wired in the DI container.

    ``tests.fakes.fake_scraper.FakeScraper``
        Deterministic in-memory fake for unit tests.
    """

    # ──────────────────────────────────────────────────────────────────────
    # Catalogue operations
    # ──────────────────────────────────────────────────────────────────────

    async def search_books(
        self,
        query: str,
        language: str = "ar",
    ) -> Result[list[ScraperResult], AppError]:
        """Search the upstream catalogue for books matching *query*.

        Parameters
        ----------
        ──────────
        query:
            Free-text search string (title, author, ISBN, or any
            combination).  The adapter is responsible for URL-encoding
            / escaping before forwarding to the upstream API.
        language:
            ISO 639-1 language code indicating the desired edition
            language.  Defaults to ``"ar"`` (Arabic), matching the
            primary Zamzam corpus.  Commonly used values: ``"ar"``
            (Arabic), ``"en"`` (English).  Adapters MUST honour this
            parameter — either by forwarding it as a query-string
            filter to the upstream API, or by post-filtering parsed
            rows in Python when the upstream API does not support it.

        Returns
        -------
        ───────
        ``Ok(list[ScraperResult])``
            Zero-or-more raw metadata dictionaries.  Each dict
            *should* contain at least the keys documented below, but
            callers **must** use ``.get()`` with sensible defaults
            because field availability differs across scrapers.

            Recommended keys (best-effort, not guaranteed):

            ┌─────────────────┬──────────┬────────────────────────────────┐
            │ Key             │ Type     │ Description                    │
            ├─────────────────┼──────────┼────────────────────────────────┤
            │ external_id     │ str      │ Scraper-specific book ID       │
            │ title           │ str      │ Book title                     │
            │ author          │ str      │ Primary author name(s)         │
            │ year            │ str|int  │ Publication year               │
            │ extension       │ str      │ File format, e.g. "epub"       │
            │ size_bytes      │ int      │ File size in bytes             │
            │ language        │ str      │ ISO 639-1 language code        │
            │ cover_url       │ str|None │ URL of cover thumbnail         │
            │ md5             │ str|None │ MD5 checksum for deduplication │
            └─────────────────┴──────────┴────────────────────────────────┘

            An empty list indicates a successful query with no matches
            — this is **not** an error condition.

        ``Err(AppError)``
            - ``AppError.INVALID_INPUT``   — *query* empty after
              trimming.
            - ``AppError.UNAVAILABLE``     — upstream returned non-2xx
              or timed out.
            - ``AppError.RATE_LIMITED``    — upstream throttled the
              request (e.g. Cloudflare 429).
            - ``AppError.PARSE_ERROR``     — upstream response could
              not be decoded (schema change, etc.).
            - ``AppError.EXTERNAL_ERROR``  — upstream returned a
              well-formed error response.
            - ``AppError.INTERNAL``        — unexpected, non-retryable
              failure.

        Notes
        -----
        ─────
        Adapters MUST enforce a reasonable timeout (≥ 10 s) and retry
        policy (≤ 3 attempts with exponential back-off) before
        surfacing an error.  Retry logic must *not* be implemented
        here in the port.

        """
        ...

    # ──────────────────────────────────────────────────────────────────────
    # Download operations
    # ──────────────────────────────────────────────────────────────────────

    async def download_book(
        self,
        external_id: str,
    ) -> Result[bytes, AppError]:
        """Fetch the binary content of a book by its scraper-specific ID.

        Parameters
        ----------
        ──────────
        external_id:
            Opaque identifier returned in the ``external_id`` field of
            a ``search_books`` result dict.  The adapter is responsible
            for resolving this to a concrete download URL.

        Returns
        -------
        ───────
        ``Ok(bytes)``
            Raw file bytes (EPUB, PDF, MOBI, etc.).  The use-case
            layer is responsible for:
            * Persisting the bytes to the file-storage port.
            * Verifying the checksum against ``Book.book_hash`` if
              available.
            * Updating the ``Book`` aggregate's ``file_uri`` /
              ``status``.

        ``Err(AppError)``
            - ``AppError.INVALID_INPUT``  — *external_id* empty.
            - ``AppError.NOT_FOUND``      — *external_id* unknown or
              expired.
            - ``AppError.UNAVAILABLE``    — download mirror
              unreachable / timeout.
            - ``AppError.RATE_LIMITED``   — mirror throttled the
              request.
            - ``AppError.EXTERNAL_ERROR`` — content exceeds the
              configured max-download size guard, or mirror returned
              a malformed response.
            - ``AppError.INTERNAL``       — unexpected, non-retryable
              failure.

        Notes
        -----
        ─────
        Adapters are permitted to follow redirect chains and select
        the fastest available mirror autonomously.  The returned
        bytes MUST be the *complete* file — partial content must
        surface as ``Err``.

        For large files (> 50 MB), adapters may choose a streaming
        strategy internally; from the port's perspective the contract
        remains ``Result[bytes, AppError]``.  If memory constraints
        require chunked delivery, introduce a separate ``stream_book``
        method in a future port version rather than changing this
        signature.

        """
        ...

    # ──────────────────────────────────────────────────────────────────────
    # Lifecycle operations (PHASE 4 FIX)
    # ──────────────────────────────────────────────────────────────────────

    async def aclose(self) -> None:
        """Release any long-lived resources held by the adapter.

        Called by the :class:`ScraperAdapter` facade during bot teardown
        so that every underlying HTTP client is closed gracefully.

        Default implementation is a no-op — concrete adapters that hold
        an httpx client (i.e. all :class:`BaseScraperAdapter` subclasses)
        should override this.

        PHASE 4 FIX: Added to the Protocol so the facade can call
        ``adapter.aclose()`` on a ``ScraperPort``-typed reference without
        pyright raising ``reportAttributeAccessIssue`` at
        ``scraper_adapter.py:210``.
        """
        ...
