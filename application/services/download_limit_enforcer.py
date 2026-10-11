"""Per-user download limit enforcer (P1-3).

application/services/download_limit_enforcer.py
────────────────────────────────────────────────────────────────────────────────

Enforces the *per-user download limit* requirement of the entitled-downloads
proxy.  Each storage-proxy hit that passes token verification calls
:meth:`try_consume`; if the user has already used their allowance within the
current window, the proxy responds 429 (``QUOTA_EXCEEDED``).

The enforcer is intentionally storage-agnostic so it is deterministic in
tests and in single-process deployments.  A Redis-backed implementation
(:class:`~infrastructure.adapters.redis_download_limit_enforcer
.RedisDownloadLimitEnforcer`) is the production wiring and is safe across
multiple uvicorn workers — the quota window is central, not per-process
(deep-audit §10.3).
"""

from __future__ import annotations

import time
from collections import defaultdict, deque

from shared.ids import UserId


class DownloadLimitEnforcer:
    """Sliding-window per-user download counter (process-local memory).

    By default the in-memory (per-process) variant is used.  Production wiring
    swaps in a Redis-backed enforcer so a limit hit on one worker is honoured
    by every other worker and survives restarts.
    """

    def __init__(self, *, max_downloads: int, window_seconds: int) -> None:
        if max_downloads <= 0 or window_seconds <= 0:
            raise ValueError("Download limit and window must be positive.")
        self._max = int(max_downloads)
        self._window = int(window_seconds)
        self._history: dict[str, deque[float]] = defaultdict(deque)

    async def try_consume(self, user_id: UserId) -> bool:
        """Record a download attempt for *user_id*, returning whether allowed.

        Returns
        -------
        ``True``  — within allowance; the download is counted.
        ``False`` — allowance exhausted for the current window (429).
        """
        now = time.monotonic()
        history = self._history[str(user_id)]
        cutoff = now - self._window
        while history and history[0] < cutoff:
            history.popleft()

        if len(history) >= self._max:
            return False

        history.append(now)
        return True

    async def usage(self, user_id: UserId) -> int:
        """Return the current count of downloads for *user_id* in the window."""
        now = time.monotonic()
        history = self._history.get(str(user_id))
        if not history:
            return 0
        cutoff = now - self._window
        while history and history[0] < cutoff:
            history.popleft()
        return len(history)
