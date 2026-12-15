"""infrastructure/bootstrap.py.

──────────────────────────────────────────────────────────────────────────────
Dependency-Injection Composition Root — Bayan Core System (Orchestrator).

This file is the slim orchestrator that wires everything together by
delegating to four specialised modules:

  1. bootstrap_core    — I/O resources (Redis, HTTP, DB engine, cache, file storage)
  2. bootstrap_repos   — All SQLAlchemy repositories
  3. bootstrap_auth    — Auth infrastructure, adapters, and use cases
  4. bootstrap_features — Feature use cases, scrapers, LLM, remaining DI wiring

ACCUMULATED PHASES (read this header before editing!)
─────────────────────────────────────────────────────
* Phase 1 baseline               : Postgres + Redis + 2-scraper system.
* Phase 2  (5-scraper facade)    : Explicit Archive/Libgen/Annas/Foulabook/arXiv
                                    adapter wiring with env opt-outs.
* Phase 3  (Channel Listener)    : GoogleBooksMetadataAdapter + IndexChannel
                                    DocumentUseCase wired into the DI graph.
* Phase 4  (Daily Discovery)     : OpenLibraryDiscoveryAdapter + RunDaily
                                    DiscoveryUseCase wired; main + worker
                                    teardowns updated.
* Phase 23 (48-category aware)   : CategoryRepo now injected into
                                    IndexChannelDocumentUseCase to enable
                                    two-pass classification across the full
                                    48-category tree.
* BAYAN MIGRATION (Centralized Core — Step 6):
    - Object storage is selected by STORAGE_BACKEND: Cloudflare R2 in
      production (R2StorageAdapter), local filesystem for dev.
    - UploadBookUseCase / NotifyUsersUseCase are now presentation-agnostic
      (no TelegramPort).  The Telegram notify adapter is built only for the
      live bot (DepsBot) and registered under TelegramPort for the Telegram
      presentation layer to deliver notifications.
    - BookRequestRepo / AuditRepo are now registered in the DI container so
      the API layer can resolve them.
 * PHASE 1 AUDIT FIX (Critical):
  *     - C-1: (legacy — _deps dict removed in Step 2.3)
 *       to stop all FakeBot() instances from sharing one dict.
 *     - C-2: (obsolete — asyncpg pool replaced by SQLAlchemy engine)
 * PHASE 2 AUDIT FIX (High):
    - H-3: setup_dependencies raises if ALL scraper sources are disabled,
      instead of booting silently with zero scraping capability.
    - H-4: LLM wiring uses an explicit Groq → Gemini fallback chain that logs
      the fallback intent and reports the last error in the final RuntimeError.
 * PHASE 3 AUDIT FIX (Medium):
    - M-5: setup_dependencies now tracks created I/O resources and closes them
      in reverse order if wiring fails partway, preventing connection leaks.
 * S9 (SaaS Transformation):
    - Entrypoint consolidation: bot_main, api_main, worker_main are canonical.
    - DI upgraded to punq: resolve() uses DiContainer (punq), get() redirects
      to resolve() for type keys.  String keys remain in _deps for teardown.
 * STAGE 2.1 (2026-07-11): Bootstrap refactored into 4 sub-modules.
    - bootstrap_core    — I/O resources + DB engine + cache
    - bootstrap_repos   — All repositories
    - bootstrap_auth    — Auth infrastructure + use cases
    - bootstrap_features — Feature use cases + external adapters
    - This file becomes a slim orchestrator.

If you patch this file again, append a phase marker at the top of the
relevant block (search for "Phase NN" to find the right home).
"""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import logging
from collections.abc import Callable
from typing import Any, TypeVar, overload

import aiohttp
from aiogram import Bot

from application.ports.external.billing_port import BillingPort
from application.ports.external.scraper_port import ScraperPort
from config.branding import USER_AGENT
from config.settings import get_settings
from infrastructure.adapters.google_books_metadata_adapter import GoogleBooksMetadataAdapter
from infrastructure.adapters.openlibrary_discovery_adapter import OpenLibraryDiscoveryAdapter
from infrastructure.di_container import DiContainer
from infrastructure.env_helpers import require_env as _require_env

logger = logging.getLogger(__name__)

_T = TypeVar("_T")


# ════════════════════════════════════════════════════════════════════════════
# Typed Bot Wrapper (for the live aiogram bot)
# ════════════════════════════════════════════════════════════════════════════


class DepsBot(Bot):
    """A typed wrapper around aiogram's Bot to hold injected dependencies."""

    def __init__(self, token: str, *args: Any, **kwargs: Any) -> None:
        super().__init__(token, *args, **kwargs)
        self._di_container = DiContainer()

    @overload
    def get(self, key: Callable[..., _T]) -> _T: ...
    @overload
    def get(self, key: type[_T]) -> _T: ...

    def get(self, key: type[_T]) -> _T:
        """Get a dependency by type key via punq resolution."""
        return self.resolve(key)

    def resolve(self, key: type[_T]) -> _T:
        """Typed dependency resolution via punq."""
        try:
            return self._di_container.resolve(key)
        except KeyError:
            raise KeyError(
                f"[Bootstrap] DI key {key!r} not registered in punq container. Check setup_dependencies() wiring."
            ) from None


# ════════════════════════════════════════════════════════════════════════════
# FakeBot — Worker / API substitute (no Telegram API calls)
# ════════════════════════════════════════════════════════════════════════════


class FakeBot:
    """بديل وهمي لـ aiogram Bot يستخدم فقط للـ worker و الـ API.

    لا يرث من Bot الحقيقي، ولا يقوم بأي اتصال مع Telegram API.

    FIX C-1
    ───────
    ``_deps`` was class-level attribute, so all ``FakeBot`` instances shared
    one dict → race conditions and dependency contamination between processes.
    Now initialised in ``__init__`` as instance-level.

     S9
     ──
     ``resolve()`` now resolves through the punq-backed DiContainer.
     ``get()`` is an alias for ``resolve()``.
    """

    def __init__(self, token: str = "", **kwargs: object) -> None:  # nosec B107
        """Initialize the fake bot."""
        self._di_container = DiContainer()

    @overload
    def get(self, key: type[_T]) -> _T: ...

    def get(self, key: type[_T]) -> _T:
        """Get a dependency by type key via punq resolution."""
        return self.resolve(key)

    def resolve(self, key: type[_T]) -> _T:
        """Typed dependency resolution via punq."""
        try:
            return self._di_container.resolve(key)
        except KeyError:
            raise KeyError(f"[FakeBot] DI key {key!r} not registered in punq container.") from None

    async def delete_webhook(self, **kwargs: object) -> None:
        """Drop the webhook (no-op for fake bot)."""
        pass

    async def close(self) -> None:
        """Close the bot (no-op for fake bot)."""
        pass

    @property
    def session(self) -> None:
        """Return None as the session (fake bot)."""
        return None


# ════════════════════════════════════════════════════════════════════════════
# Configuration helpers
# ════════════════════════════════════════════════════════════════════════════


# ════════════════════════════════════════════════════════════════════════════
# Resource lifecycle
# ════════════════════════════════════════════════════════════════════════════


async def _create_redis_client():
    """Create and ping Redis client, closing it if initialization fails."""
    from redis.asyncio import Redis

    redis_url = _require_env("REDIS_URL")
    logger.info("[Bootstrap] Connecting to Redis …")

    client: Redis = Redis.from_url(
        redis_url,
        decode_responses=True,
        socket_connect_timeout=5,
        socket_timeout=5,
        retry_on_timeout=True,
        max_connections=20,
        socket_keepalive=True,
    )

    try:
        ping_result = client.ping()
        if inspect.isawaitable(ping_result):
            await ping_result
    except BaseException:
        try:
            await client.aclose()
        except Exception:
            logger.exception("[Bootstrap] Failed to close Redis after ping failure.")
        raise

    logger.info("[Bootstrap] Redis connection established.")
    return client


async def _create_http_session() -> aiohttp.ClientSession:
    """Create aiohttp session and release connector if session creation fails."""
    try:
        import aiodns  # noqa: F401

        resolver = aiohttp.AsyncResolver(nameservers=["8.8.8.8", "1.1.1.1"])
        connector = aiohttp.TCPConnector(
            limit=20,
            ttl_dns_cache=300,
            enable_cleanup_closed=True,
            resolver=resolver,
        )
        logger.info("[Bootstrap] Custom DNS Resolver configured.")
    except ImportError:
        logger.warning("[Bootstrap] aiodns not found; using default DNS.")
        connector = aiohttp.TCPConnector(
            limit=20,
            ttl_dns_cache=300,
            enable_cleanup_closed=True,
        )

    try:
        session = aiohttp.ClientSession(
            connector=connector,
            timeout=aiohttp.ClientTimeout(total=60, connect=10),
            headers={"User-Agent": USER_AGENT},
        )
    except BaseException:
        close_result = connector.close()
        if inspect.isawaitable(close_result):
            await close_result
        raise

    logger.info("[Bootstrap] aiohttp ClientSession created.")
    return session

# ════════════════════════════════════════════════════════════════════════════
# Dependency wiring (orchestrator)
# ════════════════════════════════════════════════════════════════════════════


async def setup_dependencies(bot: Any) -> None:
    """Wire all dependencies into the punq-backed DI container.

    Orchestrator that delegates to 4 sub-modules:
      1. bootstrap_core    — I/O resources, DB engine, cache, file storage
      2. bootstrap_repos   — All repositories
      3. bootstrap_auth    — Auth infrastructure + use cases
      4. bootstrap_features — Feature use cases + external adapters

    FIX M-5: I/O resources tracked and closed in reverse order on failure.
    L-020: Double-init protection — idempotent when wiring is requested twice.
    """
    from infrastructure.bootstrap_auth import setup_auth
    from infrastructure.bootstrap_core import setup_core
    from infrastructure.bootstrap_features import setup_features
    from infrastructure.bootstrap_repos import setup_repositories

    # Double-init protection.
    #
    # FakeBot / DepsBot create an *empty* ``_di_container`` in ``__init__``, so
    # the mere presence of that attribute cannot distinguish "never wired" from
    # "already wired" — the previous ``hasattr`` check therefore warned on the
    # very first wiring and would silently re-register (punq overwrites on
    # duplicate keys) on a genuine second call, leaking the previous Redis
    # client, HTTP session and DB engine.  Track wiring with a dedicated flag
    # and make re-wiring a no-op so resources are never duplicated/overwritten.
    if getattr(bot, "_di_wired", False):
        logger.warning(
            "[Bootstrap] Container already wired — skipping re-wiring to avoid "
            "overwriting registrations and leaking I/O resources.",
        )
        return

    logger.info("[Bootstrap] ── Starting dependency wiring ──────────────────")

    if not hasattr(bot, "_di_container"):
        bot._di_container = DiContainer()

    _di = bot._di_container

        # ── 1. I/O Resources + transactional wiring ───────────────────────
    _io_resources: list[Any] = []

    try:
        redis_client = await _create_redis_client()
        _io_resources.append(redis_client)

        http_session = await _create_http_session()
        _io_resources.append(http_session)

        _di.register_instance(type(redis_client).__mro__[0], redis_client)
        _di.register_instance(aiohttp.ClientSession, http_session)

        # ── 2. Core infrastructure ────────────────────────────────────
        core = await setup_core(redis_client, http_session)

        # ── 3. Repositories ───────────────────────────────────────────
        settings = get_settings()
        repos = await setup_repositories(bot, settings)

        # ── 4. Auth infrastructure ────────────────────────────────────
        auth = await setup_auth(
            bot=bot,
            redis_client=redis_client,
            auth_session_factory=repos.auth_session_factory,
            repos=repos,
            file_storage=core.file_storage,
        )

        # ── 5. Feature use cases ──────────────────────────────────────
        await setup_features(
            bot=bot,
            redis_client=redis_client,
            auth_session_factory=repos.auth_session_factory,
            repos=repos,
            http_session=http_session,
            auth_result=auth,
            core_cache=core.cache,
            file_storage=core.file_storage,
        )

        bot._di_wired = True
        logger.info("[Bootstrap] ── Dependency wiring complete ──")

    except BaseException:
        logger.critical(
            "[Bootstrap] Dependency wiring failed; rolling back partial state.",
            exc_info=True,
        )

        # DB is created after Redis and HTTP, so dispose it first.
        try:
            from infrastructure.database.engine import close_db_engine
            await close_db_engine()
        except Exception:
            logger.exception("[Bootstrap] Database rollback failed.")

        # The decorator must not retain a cache adapter backed by closed Redis.
        try:
            from application.use_cases.decorators import set_cache_port
            set_cache_port(None)
        except Exception:
            logger.exception("[Bootstrap] Cache-port reset failed.")

        # Close only bootstrap-owned resources, in reverse creation order.
        for resource in reversed(_io_resources):
            try:
                if hasattr(resource, "aclose"):
                    await resource.aclose()
                elif hasattr(resource, "close"):
                    result = resource.close()
                    if inspect.isawaitable(result):
                        await result
            except Exception:
                logger.exception("[Bootstrap] Resource rollback failed.")

        # Discard all partially registered dependencies.
        bot._di_container = DiContainer()
        bot._di_wired = False
        raise


# ════════════════════════════════════════════════════════════════════════════
# Teardowns
# ════════════════════════════════════════════════════════════════════════════


async def teardown_dependencies(bot: DepsBot) -> None:
    """Close every long-lived resource owned by the live bot DI graph."""
    logger.info("[Bootstrap] ── Tearing down dependencies ─────────────────")
    closers = []
    _di = bot._di_container

    # Scraper facade (closes all 5 underlying adapters)
    with contextlib.suppress(Exception):
        scraper = _di.resolve(ScraperPort)  # type: ignore[type-abstract]
        if hasattr(scraper, "aclose"):
            closers.append(scraper.aclose())

    # Phase 3: Google Books HTTP client
    with contextlib.suppress(Exception):
        metadata_adapter = _di.resolve(GoogleBooksMetadataAdapter)
        if hasattr(metadata_adapter, "aclose"):
            closers.append(metadata_adapter.aclose())

    # Phase 4: OpenLibrary HTTP client
    with contextlib.suppress(Exception):
        discovery_adapter = _di.resolve(OpenLibraryDiscoveryAdapter)
        if hasattr(discovery_adapter, "aclose"):
            closers.append(discovery_adapter.aclose())

    # P1-2: Stripe billing HTTP client (Mock adapter has no aclose)
    with contextlib.suppress(Exception):
        billing_port = _di.resolve(BillingPort)  # type: ignore[type-abstract]
        if hasattr(billing_port, "aclose"):
            closers.append(billing_port.aclose())

    # Shared aiohttp session
    with contextlib.suppress(Exception):
        http_session = _di.resolve(aiohttp.ClientSession)
        if not http_session.closed:
            closers.append(http_session.close())

    # Redis
    with contextlib.suppress(Exception):
        from redis.asyncio import Redis as _RedisType

        redis_client = _di.resolve(_RedisType)
        closers.append(redis_client.aclose())

    # BAYAN AUTH MIGRATION — Phase 11: dispose SQLAlchemy engine
    try:
        from infrastructure.database.engine import close_db_engine

        await close_db_engine()
    except Exception as exc:
        logger.warning("[Bootstrap] Error disposing SQLAlchemy engine: %s", exc)

    if closers:
        await asyncio.gather(*closers, return_exceptions=True)
    logger.info("[Bootstrap] ── Teardown complete ──────────────────────────")


async def teardown_worker_dependencies(container: object) -> None:
    """Close worker-owned resources (subset of the bot teardown)."""
    _di = getattr(container, "_di_container", None)
    if _di is None:
        logger.warning("[Bootstrap] No _di_container found — skipping teardown")
        return

    # Scraper facade
    with contextlib.suppress(Exception):
        scraper = _di.resolve(ScraperPort)
        if hasattr(scraper, "aclose"):
            await scraper.aclose()

    # Phase 3: Google Books HTTP client
    with contextlib.suppress(Exception):
        metadata_adapter = _di.resolve(GoogleBooksMetadataAdapter)
        if hasattr(metadata_adapter, "aclose"):
            await metadata_adapter.aclose()

    # Phase 4: OpenLibrary HTTP client
    with contextlib.suppress(Exception):
        discovery_adapter = _di.resolve(OpenLibraryDiscoveryAdapter)
        if hasattr(discovery_adapter, "aclose"):
            await discovery_adapter.aclose()

    # P1-2: Stripe billing HTTP client (Mock adapter has no aclose)
    with contextlib.suppress(Exception):
        billing_port = _di.resolve(BillingPort)  # type: ignore[type-abstract]
        if hasattr(billing_port, "aclose"):
            await billing_port.aclose()

    # Shared aiohttp session
    with contextlib.suppress(Exception):
        import aiohttp

        http_session = _di.resolve(aiohttp.ClientSession)
        if not http_session.closed:
            await http_session.close()

    # Redis
    with contextlib.suppress(Exception):
        from redis.asyncio import Redis as _RedisType

        redis_client = _di.resolve(_RedisType)
        await redis_client.aclose()

    # BAYAN AUTH MIGRATION — Phase 11: dispose SQLAlchemy engine
    try:
        from infrastructure.database.engine import close_db_engine

        await close_db_engine()
    except Exception as exc:
        logger.warning("[Bootstrap] Error disposing SQLAlchemy engine: %s", exc)

    logger.info("[Bootstrap] Worker resources closed.")
