"""Redis Stream consumer group setup.

SAAS TRANSFORMATION — Phase 2, S11.1
────────────────────────────────────
Creates Redis Streams and consumer groups for the notification delivery
pipeline if they do not already exist.  Called once at bot startup.

Stream key:    ``notifications:tenant:{tenant_id}`` (per-tenant fan-out)
Dead-letter:   ``notif:deadletter``
Consumer group: ``bayand`` (shared across bot instances)
"""

from __future__ import annotations

import logging

from redis.asyncio import Redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)

_STREAM_PREFIX = "notifications:tenant:"
_DEAD_LETTER_STREAM = "notif:deadletter"
_CONSUMER_GROUP = "bayand"
# WebSocket push consumer group (API process).  A separate group so the API's
# WebSocket delivery never competes with the bot's Telegram delivery for the
# same stream message — each group receives an independent copy.
WS_CONSUMER_GROUP = "bayand-ws"


async def ensure_streams_and_groups(
    redis: Redis,
    tenant_ids: list[str] | None = None,
    groups: list[str] | None = None,
) -> None:
    """Create consumer groups for each tenant stream and the dead-letter stream.

    Idempotent — Redis ``XGROUP CREATE … MKSTREAM`` is a no-op when the
    consumer group already exists.

    ``groups`` lists the consumer groups to create (defaults to the bot's
    Telegram delivery group ``bayand``).  The API process passes
    ``[WS_CONSUMER_GROUP]`` to create its own WebSocket push group.
    """
    target_groups: list[str] = groups or [_CONSUMER_GROUP]
    streams: list[str] = [_DEAD_LETTER_STREAM]
    if tenant_ids:
        streams.extend(f"{_STREAM_PREFIX}{tid}" for tid in tenant_ids)

    for stream in streams:
        for group in target_groups:
            try:
                await redis.xgroup_create(
                    stream,
                    group,
                    id="0",
                    mkstream=True,
                )
                logger.debug("[RedisStream] Created group %r on stream %r", group, stream)
            except ConnectionError:
                logger.warning("[RedisStream] ConnectionError setting up stream %s — skipping", stream)
                break
            except RedisError as exc:
                if "BUSYGROUP" in str(exc):
                    continue
                logger.warning("[RedisStream] Unexpected error setting up %s: %s", stream, exc)
