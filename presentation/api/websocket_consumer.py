"""presentation/api/websocket_consumer.py — WebSocket push consumer.

Wires real-time WebSocket delivery into the notification pipeline (remediation
A3).  The notification dispatcher writes every intent to a per-tenant Redis
Stream (``notifications:tenant:{tenant_id}``).  This consumer runs inside the
**API process** and subscribes to those streams, pushing each message to any
connected WebSocket client via ``ConnectionManager.send_personal``.

Process topology
────────────────
Notification writes happen in the worker process; WebSocket connections live
in the API process.  Redis Streams bridge the two: each consumer **group**
receives an independent copy of every message.  The bot's Telegram delivery
uses group ``bayand``; this WebSocket push uses its own group
``bayand-ws`` so the two transports never compete for the same message.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import socket
from typing import Any

from redis.asyncio import Redis
from redis.exceptions import RedisError

from presentation.api.websocket import manager

logger = logging.getLogger("bayan.api.websocket_consumer")

_STREAM_PREFIX = "notifications:tenant:"
_WS_GROUP = os.environ.get("REDIS_STREAM_WS_GROUP", "bayand-ws")

# Unique consumer name per API instance — hostname + PID avoids two API
# replicas sharing a name (which causes message starvation within the group).
_HOSTNAME = socket.gethostname()
_PID = os.getpid()
_CONSUMER_NAME = os.environ.get("REDIS_STREAM_WS_CONSUMER", f"ws-{_HOSTNAME}-{_PID}")

_BLOCK_MS = 2000
_BATCH_SIZE = 10
_POLL_INTERVAL = 1.0


def _safe_ws_user_id(value: object) -> str:
    """Return the user id string from a stream message, or '' if absent."""
    raw = str(value or "")
    return raw if raw and raw not in ("None", "0") else ""


class WebSocketPushConsumer:
    """Reads ``notifications:tenant:*`` streams and pushes to WebSocket clients."""

    def __init__(self, redis: Redis, websocket_manager: Any | None = None) -> None:
        self._redis = redis
        # Default to the module-level singleton used by the WS router.
        self._manager = websocket_manager if websocket_manager is not None else manager

    async def run(self, shutdown_event: asyncio.Event) -> None:
        """Consume streams and push to connected clients until shutdown."""
        logger.info("[WSPushConsumer] started (group=%s)", _WS_GROUP)
        while not shutdown_event.is_set():
            try:
                await self._consume_streams(shutdown_event)
            except asyncio.CancelledError:
                logger.info("[WSPushConsumer] cancelled — exiting.")
                raise
            except RedisError as exc:
                logger.debug("[WSPushConsumer] Redis error (retrying): %s", exc)
                await self._sleep(shutdown_event, _POLL_INTERVAL)
            except Exception as exc:
                logger.warning("[WSPushConsumer] unexpected error: %s", exc, exc_info=True)
                await self._sleep(shutdown_event, _POLL_INTERVAL)
        logger.info("[WSPushConsumer] shutdown complete.")

    async def _consume_streams(self, shutdown_event: asyncio.Event) -> None:
        streams = await self._discover_streams()
        if not streams:
            await self._sleep(shutdown_event, _POLL_INTERVAL)
            return

        try:
            results: Any = await self._redis.xreadgroup(
                groupname=_WS_GROUP,
                consumername=_CONSUMER_NAME,
                streams={stream: ">" for stream in streams},
                count=_BATCH_SIZE,
                block=_BLOCK_MS,
            )
        except RedisError as exc:
            if "NOGROUP" in str(exc):
                await self._ensure_group(streams)
            else:
                logger.debug("[WSPushConsumer] XREADGROUP error: %s", exc)
            return

        if not results:
            return

        for stream_raw, messages in results:
            stream = str(stream_raw)
            for msg_id_raw, data in messages:
                msg_id = str(msg_id_raw)
                try:
                    await self._push_one(stream, msg_id, data)
                except Exception as exc:
                    logger.warning("[WSPushConsumer] push failed for %s msg=%s: %s", stream, msg_id, exc)
                else:
                    await self._ack(stream, msg_id)

    async def _push_one(self, stream: str, msg_id: str, data: dict[str, Any]) -> None:
        """Send a WebSocket push to the recipient if they are connected."""
        user_id = _safe_ws_user_id(data.get("user_id"))
        if not user_id:
            return

        payload = {
            "type": data.get("type", "book_available"),
            "user_id": user_id,
            "book_id": str(data.get("book_id", "")),
            "title": str(data.get("title", "") or ""),
            "author": str(data.get("author", "") or ""),
            "file_url": str(data.get("file_url", "") or "") or None,
            "legacy_file_id": str(data.get("legacy_file_id", "") or "") or None,
            "message_id": str(data.get("message_id", msg_id)),
            "tenant_id": stream[len(_STREAM_PREFIX) :] if stream.startswith(_STREAM_PREFIX) else None,
        }

        if not self._manager.is_connected(user_id):
            logger.debug(
                "[WSPushConsumer] user=%s not connected — skip push (stream=%s msg=%s)", user_id, stream, msg_id
            )
            return

        await self._manager.send_personal(user_id, payload)
        logger.info("[WSPushConsumer] pushed notification to user=%s (stream=%s msg=%s)", user_id, stream, msg_id)

    async def _ack(self, stream: str, msg_id: str) -> None:
        with contextlib.suppress(RedisError):
            await self._redis.xack(stream, _WS_GROUP, msg_id)

    async def _discover_streams(self) -> list[str]:
        try:
            cursor = 0
            streams: list[str] = []
            while True:
                cursor, keys = await self._redis.scan(cursor=cursor, match=f"{_STREAM_PREFIX}*", count=100)
                streams.extend(str(k) for k in keys)
                if cursor == 0:
                    break
            return streams
        except RedisError:
            return []

    async def _ensure_group(self, streams: list[str]) -> None:
        for stream in streams:
            try:
                await self._redis.xgroup_create(stream, _WS_GROUP, id="0", mkstream=True)
                logger.info("[WSPushConsumer] created group %r on stream %r", _WS_GROUP, stream)
            except RedisError as exc:
                if "BUSYGROUP" in str(exc):
                    continue
                logger.debug("[WSPushConsumer] group setup for %s skipped: %s", stream, exc)

    @staticmethod
    async def _sleep(shutdown_event: asyncio.Event, seconds: float) -> None:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(shutdown_event.wait(), timeout=seconds)
