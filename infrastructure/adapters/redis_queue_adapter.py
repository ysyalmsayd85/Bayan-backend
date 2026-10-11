"""Redis-backed queue adapter for harvest job enqueueing.

Implements QueuePort using Redis streams for reliable,
at-least-once delivery semantics.
"""

from __future__ import annotations

import json
import logging
import uuid

from redis.asyncio import Redis
from redis.exceptions import RedisError

from application.ports.external.queue_port import QueuePort, SourceKind
from shared.errors import AppError
from shared.ids import BookId, QueueId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)

_STREAM_KEY = "harvest:queue"
_MAX_STREAM_LEN = 100_000


class RedisQueueAdapter(QueuePort):
    """Enqueues harvest jobs onto Redis streams.

    Each job is written as a stream entry with fields:
    - ``book_id`` — the domain book identifier
    - ``source`` — ``SourceKind`` value
    - ``priority`` — integer priority hint
    """

    def __init__(self, redis: Redis, stream_key: str = _STREAM_KEY) -> None:
        self._redis = redis
        self._stream = stream_key

    async def enqueue_harvest(
        self,
        book_id: BookId,
        source: SourceKind,
        priority: int,
    ) -> Result[QueueId, AppError]:
        queue_id = QueueId(uuid.uuid4().hex)
        payload = {
            "queue_id": str(queue_id),
            "book_id": str(book_id),
            "source": str(source),
            "priority": priority,
        }
        try:
            await self._redis.xadd(
                self._stream,
                {"payload": json.dumps(payload)},
                maxlen=_MAX_STREAM_LEN,
            )
            logger.info(
                "[Queue] Enqueued harvest job=%s book_id=%s source=%s",
                queue_id,
                book_id,
                source,
            )
            return Ok(queue_id)
        except (RedisError, ConnectionError, OSError) as exc:
            logger.error("[Queue] Failed to enqueue harvest job: %s", exc)
            return Err(AppError.UNAVAILABLE)

    async def close(self) -> None:
        """No-op. Deliberately does NOT delete the stream.

        Historical versions of this method called ``DEL harvest:queue``,
        which destroyed all pending/undelivered harvest jobs on shutdown.
        The stream must survive process restarts so that unconsumed work
        is not silently dropped.  Any cleanup of fully-consumed stream
        entries is the worker's responsibility (via ``XTRIM``/``XDEL``),
        never ``DEL``.
        """
        return
