"""Outbound Port — Distributed Key-Value Cache Gateway.

application/ports/external/cache_port.py
──────────────────────────────────────────────────────────────────────────────

Defines the *pure interface* that any caching adapter must satisfy.
Implementations live in ``infrastructure/adapters/`` and may target
Redis, Memcached, or an in-process LRU store for testing.

Phase 4 status
──────────────
* No critical / medium / low defects flagged for this file in the
  audit.  Docstrings have been refined to reference concrete
  ``AppError`` values consistent with Phase 0 (``UNAVAILABLE``,
  ``CACHE_ERROR``, ``INVALID_INPUT``, ``CONFIGURATION``,
  ``INTERNAL``) so use-cases can pattern-match on stable identifiers
  rather than string-typed concept names.

Design decisions
────────────────
* All methods are async to support non-blocking I/O in adapters
  (e.g. Redis).

* All values are ``str`` at the port boundary.  Serialisation /
  deserialisation (JSON, msgpack, etc.) is the caller's responsibility.
  This keeps the port minimal and prevents coupling to any particular
  encoding library.

* ``get`` returns ``Result[str | None, AppError]``:
    - ``Ok(str)``     — cache hit; value returned.
    - ``Ok(None)``    — cache miss (key absent or TTL elapsed).  This is
                        a *normal* condition, not an error.
    - ``Err(...)``    — the cache itself is unavailable or
                        malfunctioning.
  Callers MUST distinguish these three cases.

* TTL is expressed in *seconds* as a plain ``int``.  No
  ``datetime.timedelta`` to avoid unnecessary imports in use-cases;
  conversion is trivial.

* The port is intentionally minimal (get / set / delete).  Advanced
  operations (atomic increment, pub/sub, Lua scripts) belong in
  specialised ports or are accessed directly from adapters when
  justified by context.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from shared.errors import AppError
from shared.result import Result

__all__ = ["CachePort"]


@runtime_checkable
class CachePort(Protocol):
    """Outbound port for distributed key-value cache operations.

    Implementations
    ───────────────
    ``infrastructure.adapters.redis_cache_adapter.RedisCacheAdapter``
        Production adapter backed by ``redis-py`` (async).

    ``infrastructure.adapters.in_memory_cache_adapter.InMemoryCacheAdapter``
        Thread-safe in-process LRU cache for local development and
        unit tests.

    ``tests.fakes.fake_cache.FakeCache``
        Plain ``dict``-backed fake with TTL simulation for fast unit
        tests.
    """

    # ──────────────────────────────────────────────────────────────────────
    # Read
    # ──────────────────────────────────────────────────────────────────────

    async def get(
        self,
        key: str,
    ) -> Result[str | None, AppError]:
        """Retrieve the value stored under *key*.

        Parameters
        ----------
        ──────────
        key:
            Cache key.  Must be a non-empty string.  Key namespacing
            (e.g. ``"user:{user_id}:session"``) is the caller's concern.

        Returns
        -------
        ───────
        ``Ok(str)``
            The stored string value; the key exists and has not expired.
        ``Ok(None)``
            Cache miss — the key is absent or its TTL has elapsed.
            This is a normal, non-error condition.

        ``Err(AppError)``
            - ``AppError.INVALID_INPUT`` — *key* is empty.
            - ``AppError.UNAVAILABLE``   — connection to the cache
              backend failed or timed out.
            - ``AppError.CONFIGURATION`` — auth failure (e.g. wrong
              Redis password).
            - ``AppError.CACHE_ERROR``   — protocol / type error
              (WRONGTYPE, OOM, etc.).
            - ``AppError.INTERNAL``      — unexpected, non-retryable
              failure.

        Notes
        -----
        ─────
        Callers MUST NOT treat ``Ok(None)`` as an error; it signals
        that the downstream source of truth should be consulted instead.

        """
        ...

    # ──────────────────────────────────────────────────────────────────────
    # Write
    # ──────────────────────────────────────────────────────────────────────

    async def set(
        self,
        key: str,
        value: str,
        ttl_seconds: int,
    ) -> Result[None, AppError]:
        """Store *value* under *key* with an absolute expiry of *ttl_seconds*.

        Parameters
        ----------
        ──────────
        key:
            Cache key (non-empty string).
        value:
            Serialised payload (non-empty string).  Use-cases serialise
            domain objects to JSON / msgpack before calling this method.
        ttl_seconds:
            Time-to-live in seconds (must be > 0).  After this duration
            the key is automatically evicted by the backend.  Adapters
            MUST reject ``ttl_seconds <= 0`` and surface
            ``AppError.INVALID_INPUT`` wrapped in ``Err``.

        Returns
        -------
        ───────
        ``Ok(None)``
            Value stored successfully.

        ``Err(AppError)``
            - ``AppError.INVALID_INPUT`` — *key* / *value* empty, or
              *ttl_seconds* ≤ 0.
            - ``AppError.UNAVAILABLE``   — backend unreachable.
            - ``AppError.CONFIGURATION`` — auth failure.
            - ``AppError.CACHE_ERROR``   — protocol / type error.
            - ``AppError.INTERNAL``      — unexpected, non-retryable
              failure.

        Notes
        -----
        ─────
        Semantics are **SET … EX ttl_seconds** (Redis terminology):
        this is an unconditional upsert.  Use-cases that need
        "set if not exists" (SETNX) semantics must introduce a
        dedicated ``set_if_absent`` method in a future port revision.

        """
        ...

    # ──────────────────────────────────────────────────────────────────────
    # Delete
    # ──────────────────────────────────────────────────────────────────────

    async def delete(
        self,
        key: str,
    ) -> Result[None, AppError]:
        """Remove *key* and its associated value from the cache.

        Parameters
        ----------
        ──────────
        key:
            Cache key to remove (non-empty string).

        Returns
        -------
        ───────
        ``Ok(None)``
            Key deleted successfully **or** key was already absent.
            Deletion is idempotent: the absence of a key is *not* an
            error.

        ``Err(AppError)``
            - ``AppError.INVALID_INPUT`` — *key* is empty.
            - ``AppError.UNAVAILABLE``   — backend unreachable.
            - ``AppError.CONFIGURATION`` — auth failure.
            - ``AppError.CACHE_ERROR``   — protocol error.
            - ``AppError.INTERNAL``      — unexpected, non-retryable
              failure.

        Notes
        -----
        ─────
        Idempotency contract: adapters MUST NOT surface an error when
        the key is already absent.  Callers rely on this guarantee to
        implement safe cache-invalidation logic without defensive
        pre-checks.

        Bulk deletion (e.g. invalidating all keys for a user) is out
        of scope for this port.  Introduce a ``delete_pattern`` method
        if required, keeping in mind that pattern-based deletion is
        not atomic and can be expensive on large keyspaces.

        """
        ...
