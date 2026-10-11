"""config/rate_limits.py — Per-handler-type rate limit definitions for Telegram bots.

Each entry corresponds to a named aiogram ``Router`` and defines how many
requests a single user may fire within a sliding window before being
throttled.  Limits are enforced by ``ThrottlingMiddleware``.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class _HandlerLimit:
    max_requests: int
    window_seconds: int


# ── Router name → (max_requests, window_seconds) ──────────────────────────
_RATE_LIMITS: dict[str, _HandlerLimit] = {
    "start": _HandlerLimit(max_requests=5, window_seconds=60),
    "help": _HandlerLimit(max_requests=5, window_seconds=60),
    "categories": _HandlerLimit(max_requests=20, window_seconds=60),
    "download": _HandlerLimit(max_requests=10, window_seconds=60),
    "book_action": _HandlerLimit(max_requests=15, window_seconds=60),
    "admin": _HandlerLimit(max_requests=10, window_seconds=60),
    "admin_queue": _HandlerLimit(max_requests=10, window_seconds=60),
    "admin_upload": _HandlerLimit(max_requests=5, window_seconds=60),
    "admin_users": _HandlerLimit(max_requests=10, window_seconds=60),
    "search": _HandlerLimit(max_requests=15, window_seconds=60),
    "chat": _HandlerLimit(max_requests=10, window_seconds=60),
}

_DEFAULT_LIMIT = _HandlerLimit(max_requests=20, window_seconds=60)

# Routers that should NOT be throttled (e.g. channel listener).
_THROTTLE_EXEMPT: frozenset[str] = frozenset({"channel_listener"})


def get_limit(router_name: str) -> _HandlerLimit | None:
    """Return the rate limit for *router_name*, or ``None`` if exempt."""
    if router_name in _THROTTLE_EXEMPT:
        return None
    return _RATE_LIMITS.get(router_name, _DEFAULT_LIMIT)
