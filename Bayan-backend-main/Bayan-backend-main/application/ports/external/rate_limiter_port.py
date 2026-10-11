"""RateLimiterPort — outbound port for rate-limit enforcement.

BAYAN AUTH MIGRATION — Phase 2.D
─────────────────────────────────
Used by auth use cases to check and increment rate-limit counters
(specifically for login attempt limiting).
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class RateLimiterPort(Protocol):
    """Outbound port: sliding-window rate limiting."""

    async def is_allowed(self, key: str, max_attempts: int, window_seconds: int) -> bool:
        """Check and increment the rate-limit counter for *key*.

        Returns ``True`` if the action is allowed (under the limit),
        ``False`` if the limit has been exceeded.
        """
        ...

    async def reset(self, key: str) -> None:
        """Clear the rate-limit counter for *key* (e.g. on successful login)."""
        ...
