"""presentation/api/websocket.py — WebSocket ConnectionManager.

Manages real-time push connections for authenticated users.

PHASE 3 (P3-16 / M-series) hardening:
- M-4: fan-out iterates a snapshot taken under the lock; ``disconnect`` is
  idempotent — a concurrent disconnect can no longer raise
  ``RuntimeError: list changed size during iteration``.
- Write serialization / backpressure: each connection carries its own
  ``asyncio.Lock`` and sends are bounded by a ``wait_for`` timeout so a slow
  or stalled peer cannot block the whole fan-out or delay shutdown
  indefinitely.
- Per-user connection cap to bound memory (M-5).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger("bayan.api.websocket")

_SEND_TIMEOUT_SECONDS = 15.0
_MAX_CONNECTIONS_PER_USER = 5


class _Connection:
    __slots__ = ("lock", "ws")

    def __init__(self, ws: WebSocket) -> None:
        self.ws = ws
        self.lock = asyncio.Lock()


class ConnectionManager:
    """Track active WebSocket connections per user."""

    def __init__(self) -> None:
        self._connections: dict[str, list[_Connection]] = {}
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket, user_id: str, *, accepted: bool = False) -> None:
        """Accept (unless already accepted by the caller) and register a connection."""
        if not accepted:
            await websocket.accept()
        conn = _Connection(websocket)
        async with self._lock:
            conns = self._connections.setdefault(user_id, [])
            if len(conns) >= _MAX_CONNECTIONS_PER_USER:
                # Evict the oldest connection for this user to bound memory.
                evicted = conns.pop(0)
                await _safe_close(evicted.ws, code=1013, reason="Too many connections")
            conns.append(conn)
        logger.info("[WS] User %s connected (%d active).", user_id, len(self._connections.get(user_id, [])))

    async def disconnect(self, websocket: WebSocket, user_id: str) -> None:
        """Unregister a WebSocket connection (idempotent)."""
        async with self._lock:
            conns = self._connections.get(user_id)
            if not conns:
                return
            conns[:] = [c for c in conns if c.ws is not websocket]
            if not conns:
                del self._connections[user_id]
        logger.info("[WS] User %s disconnected.", user_id)

    async def send_personal(self, user_id: str, data: dict[str, Any]) -> None:
        """Send a JSON message to all connections of *user_id* (snapshot iter)."""
        async with self._lock:
            conns = self._connections.get(user_id, [])
            if not conns:
                return
            snapshot = list(conns)
        payload = json.dumps(data)
        for conn in snapshot:
            try:
                async with conn.lock:
                    await asyncio.wait_for(conn.ws.send_text(payload), timeout=_SEND_TIMEOUT_SECONDS)
            except Exception:
                await self.disconnect(conn.ws, user_id)

    def is_connected(self, user_id: str) -> bool:
        return bool(self._connections.get(user_id))

    @property
    def active_count(self) -> int:
        return sum(len(c) for c in self._connections.values())

    async def shutdown(self) -> None:
        """Close all active WebSocket connections on server shutdown."""
        async with self._lock:
            conns = [(c.ws, uid) for uid, conns in self._connections.items() for c in conns]
            self._connections.clear()

        for ws, user_id in conns:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(ws.close(code=1001, reason="Server shutting down"), timeout=5.0)
            logger.info("[WS] Closed connection for user %s during shutdown.", user_id)
        logger.info("[WS] Shutdown: closed %d connection(s).", len(conns))


async def _safe_close(websocket: WebSocket, code: int, reason: str) -> None:
    with contextlib.suppress(Exception):
        await asyncio.wait_for(websocket.close(code=code, reason=reason), timeout=5.0)


manager = ConnectionManager()
