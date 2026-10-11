"""TokenStorePort — outbound port for ephemeral token storage.

BAYAN AUTH MIGRATION — Phase 2.C
─────────────────────────────────
Stores short-lived tokens (magic link tokens, link tokens, verification codes)
in Redis with automatic TTL-based expiry.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class TokenStorePort(Protocol):
    """Outbound port: ephemeral key-value storage with TTL.

    All tokens are stored as strings and auto-expire.
    """

    async def setex(
        self,
        key: str,
        value: str,
        ttl_seconds: int,
    ) -> None:
        """Store *value* at *key* with a TTL of *ttl_seconds*.

        If the key already exists, it is overwritten.
        """
        ...

    async def get(self, key: str) -> str | None:
        """Retrieve the value at *key*, or ``None`` if expired/missing."""
        ...

    async def delete(self, key: str) -> None:
        """Remove *key* immediately (e.g. after one-time consumption)."""
        ...

    async def consume(self, key: str) -> str | None:
        """Atomically retrieve and delete *key*.

        Returns the value if it existed, ``None`` otherwise.
        This prevents race conditions on one-time tokens.
        """
        ...
