"""infrastructure/adapters/scraper_adapter.py.

──────────────────────────────────────────────────────────────────────────────
Unified Scraper Facade — 5-Adapter Edition.

PURPOSE
───────
Composes :class:`ArchiveOrgAdapter`, :class:`LibgenAdapter`,
:class:`AnnasArchiveAdapter`, :class:`FoulaBookAdapter`, and
:class:`ArxivAdapter` behind a single :class:`ScraperPort` interface
so :class:`HarvestBookUseCase` doesn't need to know how many sources
exist or how to route between them.

PARALLEL SEARCH STRATEGY
────────────────────────
The legacy facade tried Libgen → fall-back to Anna's Archive
*sequentially*.  This adapter fires all 5 adapters in parallel via
:func:`asyncio.gather` (``return_exceptions=True``) — total search
time becomes ``max(adapter_latency)`` instead of ``sum(…)``, a ~3-4×
speedup in the common case.

Failure of one adapter never poisons the round: exceptions are
swallowed and logged, and the merged candidate list is still
returned.

COMPOSITE ``external_id``
─────────────────────────
Every adapter speaks its own ID dialect:

* Libgen        → MD5 hash         (``"abc123…"``)
* Anna's Archive → MD5 hash         (``"abc123…"``)
* Archive.org   → identifier       (``"KitabAlAghani-v1"``)
* Foulabook     → URL slug         (``"al-arabiyya-bayna-yadayk"``)
* arXiv         → arXiv ID         (``"2301.00001v1"``)

The :class:`ScraperPort` contract gives the use case only the
``external_id``, with no field to disambiguate which adapter should
handle the download.  We solve this by prefixing every ID with its
source:

::

    "libgen:abc123…"
    "archive_org:KitabAlAghani-v1"
    "annas_archive:abc123…"
    "foulabook:al-arabiyya-bayna-yadayk"
    "arxiv:2301.00001v1"

:meth:`download_book` parses the prefix and dispatches to the right
adapter with the raw ID.  IDs without a prefix (legacy data) are
attempted against Libgen → Anna's Archive in priority order, since
those two accept MD5-shaped strings.

PRIORITY WEIGHTING
──────────────────
Legacy ``scraper_manager.PRIORITY_SOURCES = ["Archive", "Libgen"]``
gave deterministic precedence by trying them first.  In a parallel
world we replicate the same ranking by adding a **priority bonus**
(``_PRIORITY_BONUS``) to the score of every candidate from a
priority source.  Tie-breaking still favours priority sources, but
a clearly better match from a non-priority source can still win —
which is what we want.

CLEAN ARCHITECTURE COMPLIANCE
─────────────────────────────
* Implements :class:`ScraperPort` Protocol — passes
  ``isinstance(facade, ScraperPort)``.
* Returns ``Result[T, AppError]``; no exceptions leak.
* Constructor takes already-constructed adapters via DI — no
  hidden ``__init__`` allocations beyond defaults for backwards
  compatibility with the existing bootstrap.

PHASE 21 NOTES
──────────────
* All five adapters inherit from :class:`BaseScraperAdapter`, so the
  Nuclear Fallback semantics apply transparently — the facade does
  not need to know about Cloudflare.
* :meth:`aclose` closes every adapter in parallel.
* ``BAD_SOURCES`` filtering is now an *exclusion at construction
  time*, not a runtime check.  Hindawi and Noor Book are simply not
  wired up.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Mapping
from typing import Final

from prometheus_client import Counter, Histogram

from application.ports.external.scraper_port import ScraperPort
from config.settings import get_settings
from infrastructure.resilience.circuit_breaker import CircuitBreaker
from shared.errors import AppError
from shared.result import Err, Ok, Result

from .annas_archive_adapter import AnnasArchiveAdapter
from .archive_org_adapter import ArchiveOrgAdapter
from .arxiv_adapter import ArxivAdapter
from .foulabook_adapter import FoulaBookAdapter
from .libgen_adapter import LibgenAdapter

logger = logging.getLogger(__name__)

# Prometheus metrics for scraper results per source.
_SCRAPER_RESULTS = Counter(
    "bayan_scraper_results_total",
    "Scraper results by source and status",
    labelnames=["source", "status"],
)

_SCRAPER_DURATION = Histogram(
    "bayan_scraper_duration_seconds",
    "Scraper operation latency in seconds by source and operation",
    labelnames=["source", "operation"],
    buckets=(0.1, 0.5, 1.0, 2.5, 5.0, 10.0, 15.0, 25.0, 40.0, 60.0),
)


# ══════════════════════════════════════════════════════════════════════════════
# Configuration
# ══════════════════════════════════════════════════════════════════════════════

# Adapter source-name constants — must match ``adapter.source_name`` exactly.
_SRC_ARCHIVE: Final[str] = "archive_org"
_SRC_LIBGEN: Final[str] = "libgen"
_SRC_ANNAS: Final[str] = "annas_archive"
_SRC_FOULA: Final[str] = "foulabook"
_SRC_ARXIV: Final[str] = "arxiv"

# Priority sources — receive a score bonus so they sort to the top when
# the title-match quality is comparable.  Mirrors the legacy
# ``scraper_manager.PRIORITY_SOURCES``.
_PRIORITY_SOURCES: Final[frozenset[str]] = frozenset(
    {
        _SRC_ARCHIVE,
        _SRC_LIBGEN,
    }
)

# Bonus added to the ``score`` field of every candidate whose source is
# in :data:`_PRIORITY_SOURCES`.  Calibrated so:
#   - 70 (substring) from priority  ==  100 (exact) from non-priority
#   - 100 (exact)    from priority  > everything else
_PRIORITY_BONUS: Final[int] = 30

# Maximum results to return from a single :meth:`search_books` call.
# Each adapter already caps internally; this is the global cap *after* merge.
_MAX_MERGED_RESULTS: Final[int] = 50

# Composite-ID separator
_ID_SEPARATOR: Final[str] = ":"

# Fallback order for legacy IDs (no prefix).  Tried sequentially until
# one returns Ok.  Both adapters accept MD5-shaped strings.
_LEGACY_FALLBACK_ORDER: Final[tuple[str, ...]] = (_SRC_LIBGEN, _SRC_ANNAS)


# ══════════════════════════════════════════════════════════════════════════════
# Facade
# ══════════════════════════════════════════════════════════════════════════════


class ScraperAdapter(ScraperPort):
    """Unified facade composing five concrete scraper adapters.

    Parameters
    ----------
    ──────────
    archive_adapter / libgen_adapter / annas_adapter / foula_adapter /
    arxiv_adapter:
        Pre-constructed adapter instances injected by the bootstrap.
        Pass ``None`` for any to fall back to a default construction —
        useful for tests that want to disable a specific source.

    Notes
    -----
    ─────
    The facade does NOT own the lifecycle of its adapters unless they
    were constructed with default arguments here.  If the caller
    injected them, the caller is responsible for closing them — but
    :meth:`aclose` will still attempt to close every adapter
    defensively (idempotent operation on httpx clients).

    """

    def __init__(
        self,
        *,
        archive_adapter: ArchiveOrgAdapter | None = None,
        libgen_adapter: LibgenAdapter | None = None,
        annas_adapter: AnnasArchiveAdapter | None = None,
        foula_adapter: FoulaBookAdapter | None = None,
        arxiv_adapter: ArxivAdapter | None = None,
    ) -> None:
        """Initialize the unified scraper facade."""
        # Keep explicit None to allow disabled sources (fault isolation).
        self._archive = archive_adapter
        self._libgen = libgen_adapter
        self._annas = annas_adapter
        self._foula = foula_adapter
        self._arxiv = arxiv_adapter

        # Source-name → adapter lookup for download routing.
        self._by_source: Mapping[str, ScraperPort] = {
            name: adp
            for name, adp in (
                (_SRC_ARCHIVE, self._archive),
                (_SRC_LIBGEN, self._libgen),
                (_SRC_ANNAS, self._annas),
                (_SRC_FOULA, self._foula),
                (_SRC_ARXIV, self._arxiv),
            )
            if adp is not None
        }

        # Ordered list used for parallel search.
        self._all_adapters: list[ScraperPort] = list(self._by_source.values())

        settings = get_settings()
        self._breakers: dict[str, CircuitBreaker] = {
            name: CircuitBreaker(
                name=name,
                failure_threshold=settings.BOOK_IMPORT_SOURCE_FAILURE_THRESHOLD,
                recovery_seconds=settings.BOOK_IMPORT_SOURCE_RECOVERY_SECONDS,
            )
            for name in self._by_source
        }

    # ══════════════════════════════════════════════════════════════════════
    # Lifecycle
    # ══════════════════════════════════════════════════════════════════════

    async def aclose(self) -> None:
        """Close every wrapped adapter in parallel.

        Each underlying adapter exposes ``aclose`` from
        :class:`BaseScraperAdapter`.  We gather them so a slow close
        on one adapter doesn't block the others.
        """
        tasks = [adapter.aclose() for adapter in self._all_adapters if hasattr(adapter, "aclose")]
        if not tasks:
            return
        await asyncio.gather(*tasks, return_exceptions=True)

    # ══════════════════════════════════════════════════════════════════════
    # ScraperPort: search
    # ══════════════════════════════════════════════════════════════════════

    async def search_books(
        self,
        query: str,
        language: str = "ar",
    ) -> Result[list[dict], AppError]:
        """Search every adapter in parallel, merge, dedupe, and score-sort.

        Returns
        -------
        ───────
        ``Ok(list[dict])``
            Merged candidates from all adapters that returned data.
            Empty list when no adapter found anything.
        ``Err(AppError.UNAVAILABLE)``
            ALL adapters failed.  This is the strictest condition we
            return Err on — partial successes always return Ok.

        """
        if not query or not query.strip():
            logger.debug("ScraperAdapter.search_books: empty query → Ok([])")
            return Ok([])

        logger.info(
            "ScraperAdapter: parallel search across %d adapters for query=%r lang=%s",
            len(self._all_adapters),
            query[:60],
            language,
        )

        if not self._all_adapters:
            logger.warning("ScraperAdapter.search_books: no active sources configured")
            return Err(AppError.UNAVAILABLE)

        # ── Fire all adapters in parallel (per-source isolation) ──────────
        async def _search_with_metrics(
            adapter: ScraperPort, q: str, lang: str
        ) -> Result[list[dict[str, object]], AppError]:
            source = adapter.source_name  # type: ignore[attr-defined]
            breaker = self._breakers.get(source)
            if breaker and not breaker.allow():
                logger.warning("ScraperAdapter: circuit open for %s — skipping search", source)
                return Err(AppError.UNAVAILABLE)
            start = time.monotonic()
            timeout_s = float(get_settings().BOOK_IMPORT_OPERATION_TIMEOUT_SECONDS)
            try:
                result = await asyncio.wait_for(adapter.search_books(q, lang), timeout=timeout_s)
            except TimeoutError:
                if breaker:
                    breaker.record_failure()
                _SCRAPER_RESULTS.labels(source=source, status="timeout").inc()
                logger.warning("ScraperAdapter: %s search timed out after %.1fs", source, timeout_s)
                return Err(AppError.UNAVAILABLE)
            except Exception as exc:
                if breaker:
                    breaker.record_failure()
                _SCRAPER_RESULTS.labels(source=source, status="exception").inc()
                logger.warning("ScraperAdapter: %s search exception: %s", source, exc)
                return Err(AppError.UNAVAILABLE)
            finally:
                _SCRAPER_DURATION.labels(source=source, operation="search").observe(time.monotonic() - start)

            if result.is_ok():
                if breaker:
                    breaker.record_success()
            else:
                if breaker:
                    breaker.record_failure()
            return result

        tasks = [asyncio.create_task(_search_with_metrics(adapter, query, language)) for adapter in self._all_adapters]
        raw_results = await asyncio.gather(*tasks, return_exceptions=True)

        # ── Merge with composite-ID rewriting and priority bonus ──────────
        merged: list[dict] = []
        error_count: int = 0
        per_source_log: dict[str, int] = {}

        for adapter, raw in zip(self._all_adapters, raw_results, strict=True):
            source = adapter.source_name  # type: ignore[attr-defined]

            if isinstance(raw, BaseException):
                error_count += 1
                _SCRAPER_RESULTS.labels(source=source, status="exception").inc()
                logger.warning(
                    "ScraperAdapter: %s raised %s — skipping",
                    source,
                    type(raw).__name__,
                )
                continue

            if raw.is_err():
                error_count += 1
                _SCRAPER_RESULTS.labels(source=source, status="error").inc()
                logger.info(
                    "ScraperAdapter: %s returned Err(%s)",
                    source,
                    raw.unwrap_err().name,
                )
                continue

            adapter_results = raw.unwrap()
            _SCRAPER_RESULTS.labels(source=source, status="ok").inc()
            per_source_log[source] = len(adapter_results)
            merged.extend(self._normalise_candidates(adapter_results, source))

        # ── Hard-fail only when EVERY adapter failed ──────────────────────
        if not self._all_adapters:
            return Err(AppError.UNAVAILABLE)
        if error_count == len(self._all_adapters) and not merged:
            logger.error(
                "ScraperAdapter: ALL %d adapters failed for query=%r",
                len(self._all_adapters),
                query[:60],
            )
            return Err(AppError.UNAVAILABLE)
        if merged and error_count:
            logger.warning(
                "ScraperAdapter: %d/%d sources failed but %d candidate(s) available.",
                error_count,
                len(self._all_adapters),
                len(merged),
            )

        # ── Sort & cap ────────────────────────────────────────────────────
        merged.sort(key=lambda c: c.get("score", 0), reverse=True)
        if len(merged) > _MAX_MERGED_RESULTS:
            merged = merged[:_MAX_MERGED_RESULTS]

        logger.info(
            "ScraperAdapter: merged %d candidate(s) — breakdown=%s",
            len(merged),
            per_source_log,
        )
        return Ok(merged)

    # ──────────────────────────────────────────────────────────────────────
    # Internal: candidate normalisation
    # ──────────────────────────────────────────────────────────────────────

    @staticmethod
    def _normalise_candidates(
        candidates: list[dict],
        source: str,
    ) -> list[dict]:
        """Rewrite each candidate's ``external_id`` into composite form.

        Also applies the priority bonus and removes empty / invalid
        rows defensively (some adapters can emit partial dicts when
        a sub-fetch fails).
        """
        normalised: list[dict] = []
        priority_bonus = _PRIORITY_BONUS if source in _PRIORITY_SOURCES else 0

        for c in candidates:
            raw_id = c.get("external_id") or c.get("identifier") or c.get("md5")
            if not raw_id or not isinstance(raw_id, str):
                continue

            # Composite ID — facade-managed.  The original raw ID is
            # preserved in `_raw_id` for debugging / future use.
            composite = f"{source}{_ID_SEPARATOR}{raw_id}"

            # Defensive copy so we don't mutate the adapter's dict
            patched = dict(c)
            patched["external_id"] = composite
            patched["_raw_id"] = raw_id
            patched["source"] = source  # ensure source is set
            patched["score"] = int(patched.get("score", 0)) + priority_bonus
            normalised.append(patched)

        return normalised

    # ══════════════════════════════════════════════════════════════════════
    # ScraperPort: download
    # ══════════════════════════════════════════════════════════════════════

    async def download_book(
        self,
        external_id: str,
    ) -> Result[bytes, AppError]:
        """Route the download to the adapter encoded in ``external_id``.

        Accepts:
            * Composite form ``"source:raw_id"`` (new — preferred).
            * Bare ``"raw_id"`` (legacy — falls back through
              Libgen → Anna's Archive).
        """
        if not external_id or not external_id.strip():
            return Err(AppError.INVALID_ARGUMENT)

        ident = external_id.strip()
        source, raw_id = self._parse_composite_id(ident)

        if source is None:
            return await self._legacy_fallback_download(raw_id)

        adapter = self._by_source.get(source)
        if adapter is None:
            logger.warning(
                "ScraperAdapter.download_book: unknown source prefix %r → legacy fallback",
                source,
            )
            return await self._legacy_fallback_download(raw_id)

        breaker = self._breakers.get(source)
        if breaker and not breaker.allow():
            logger.warning("ScraperAdapter.download_book: circuit open for %s", source)
            return Err(AppError.UNAVAILABLE)

        logger.info("ScraperAdapter.download_book: routing %s → %s", ident[:80], source)
        start = time.monotonic()
        timeout_s = float(get_settings().BOOK_IMPORT_OPERATION_TIMEOUT_SECONDS)
        try:
            result = await asyncio.wait_for(adapter.download_book(raw_id), timeout=timeout_s)
        except TimeoutError:
            if breaker:
                breaker.record_failure()
            logger.warning("ScraperAdapter.download_book: %s timed out after %.1fs", source, timeout_s)
            return Err(AppError.UNAVAILABLE)
        except Exception as exc:
            if breaker:
                breaker.record_failure()
            logger.warning("ScraperAdapter.download_book: %s exception: %s", source, exc)
            return Err(AppError.UNAVAILABLE)
        finally:
            _SCRAPER_DURATION.labels(source=source, operation="download").observe(time.monotonic() - start)

        if result.is_ok():
            if breaker:
                breaker.record_success()
        else:
            if breaker:
                breaker.record_failure()
        return result

    # ──────────────────────────────────────────────────────────────────────
    # Internal: ID parsing & legacy fallback
    # ──────────────────────────────────────────────────────────────────────

    @staticmethod
    def _parse_composite_id(ident: str) -> tuple[str | None, str]:
        """Split a composite ID into ``(source, raw_id)``.

        Returns ``(None, ident)`` when no recognised prefix is present —
        the caller must then route via the legacy fallback chain.
        """
        if _ID_SEPARATOR not in ident:
            return None, ident

        prefix, _, rest = ident.partition(_ID_SEPARATOR)
        prefix = prefix.strip().lower()

        # Guard: a hex MD5 contains no ':' so any presence of one means
        # we're looking at a composite ID.  Empty rest is a malformed
        # composite — treat as legacy.
        if not rest:
            return None, ident

        # Accept only known prefixes; otherwise it might be e.g. a URL
        # (``http://…``) we shouldn't blindly split.
        if prefix in {_SRC_ARCHIVE, _SRC_LIBGEN, _SRC_ANNAS, _SRC_FOULA, _SRC_ARXIV}:
            return prefix, rest

        return None, ident

    async def _legacy_fallback_download(
        self,
        raw_id: str,
    ) -> Result[bytes, AppError]:
        """Try the legacy MD5-friendly adapters in order until one succeeds."""
        last_error: AppError = AppError.NOT_FOUND
        for source in _LEGACY_FALLBACK_ORDER:
            adapter = self._by_source.get(source)
            if adapter is None:
                continue
            breaker = self._breakers.get(source)
            if breaker and not breaker.allow():
                continue
            logger.info("ScraperAdapter.download_book[legacy]: trying %s for raw_id=%s", source, raw_id[:80])
            start = time.monotonic()
            timeout_s = float(get_settings().BOOK_IMPORT_OPERATION_TIMEOUT_SECONDS)
            try:
                result = await asyncio.wait_for(adapter.download_book(raw_id), timeout=timeout_s)
            except Exception as exc:
                if breaker:
                    breaker.record_failure()
                logger.warning("ScraperAdapter.download_book[legacy]: %s failed: %s", source, exc)
                last_error = AppError.UNAVAILABLE
                continue
            finally:
                _SCRAPER_DURATION.labels(source=source, operation="download").observe(time.monotonic() - start)
            if result.is_ok():
                if breaker:
                    breaker.record_success()
                return result
            last_error = result.unwrap_err()
            if breaker:
                breaker.record_failure()
            if last_error in (AppError.FILE_TOO_LARGE, AppError.INVALID_ARGUMENT):
                return result

        logger.warning(
            "ScraperAdapter.download_book[legacy]: every fallback failed for raw_id=%s — last=%s",
            raw_id[:80],
            last_error.name,
        )
        return Err(last_error)
