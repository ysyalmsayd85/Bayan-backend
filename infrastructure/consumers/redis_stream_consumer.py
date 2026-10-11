"""Redis Stream delivery consumer.

SAAS TRANSFORMATION — Phase 2, S11.3 / S11.4
─────────────────────────────────────────────
Subscribes to ``notifications:tenant:*`` streams via ``XREADGROUP`` and
delivers books to Telegram users.  Failed deliveries are retried up to 3
times, then moved to a dead-letter stream (``notif:deadletter``).

The existing ``OutboxDeliveryConsumer`` (Postgres poll) runs as a safety
net alongside this consumer to catch any messages that were not delivered
via the stream.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import socket
from typing import Any

from aiogram import Bot
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
)
from aiogram.types import InlineKeyboardMarkup
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.book_request_repo import BookRequestRepo
from application.ports.repositories.category_repo import CategoryRepo
from infrastructure.consumers.shared import RateLimitedError, build_delivery_card, mark_request_fulfilled
from infrastructure.database.engine import get_async_session_factory
from shared.ids import BookId, UserId

logger = logging.getLogger("bayan.stream_consumer")

_STREAM_PREFIX = "notifications:tenant:"
_DEAD_LETTER_STREAM = "notif:deadletter"
_CONSUMER_GROUP = os.environ.get("REDIS_STREAM_GROUP", "bayand")
_SENTRY_DSN: str = os.environ.get("SENTRY_DSN", "")

_DLQ_DEPTH: Any
_HAS_PROMETHEUS = False
try:  # prometheus_client is an optional dependency
    from prometheus_client import Gauge

    _HAS_PROMETHEUS = True
    _DLQ_DEPTH = Gauge(
        "bayan_stream_dead_letter_queue_depth",
        "Messages currently sitting in the Redis dead-letter stream",
    )
except Exception:  # pragma: no cover - metrics are best-effort
    _DLQ_DEPTH = None

# P3-11: unique consumer name per worker — hostname + PID prevents
# two workers from sharing the same name and causing message starvation.
_HOSTNAME = socket.gethostname()
_PID = os.getpid()
_CONSUMER_NAME = os.environ.get(
    "REDIS_STREAM_CONSUMER",
    f"worker-{_HOSTNAME}-{_PID}",
)

_BLOCK_MS = 2000
_BATCH_SIZE = 10
_MAX_ATTEMPTS = 3
_POLL_INTERVAL = 1.0

_CLAIM_PENDING_SQL = text("""
    SELECT id, user_id, book_id, title, author,
           file_url, legacy_file_id, attempts
    FROM notification_outbox
    WHERE status = 'pending' AND attempts < :max_attempts
    ORDER BY created_at ASC
    LIMIT 1
    FOR UPDATE SKIP LOCKED
""")

_MARK_FAILED_SQL = text("""
    UPDATE notification_outbox
    SET status = 'failed', attempts = attempts + 1
    WHERE id = :outbox_id
""")


def _safe_int(value: object) -> int | None:
    """Best-effort coercion to int; returns None for non-numeric ids."""
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


class RedisStreamDeliveryConsumer:
    """Reads from Redis Streams and delivers notifications to Telegram users.

    Falls back to Postgres outbox on Redis unavailability.
    """

    def __init__(
        self,
        bot: Bot,
        redis: Redis,
        request_repo: BookRequestRepo,
        book_repo: BookRepo | None = None,
        category_repo: CategoryRepo | None = None,
    ) -> None:
        self._bot = bot
        self._redis = redis
        self._request_repo = request_repo
        self._book_repo = book_repo
        self._category_repo = category_repo
        self._session_factory = get_async_session_factory()

    async def run(self, shutdown_event: asyncio.Event) -> None:
        logger.info("[RedisStreamConsumer] started (batch=%d, block=%dms)", _BATCH_SIZE, _BLOCK_MS)
        while not shutdown_event.is_set():
            try:
                await self._consume_streams(shutdown_event)
            except asyncio.CancelledError:
                logger.info("[RedisStreamConsumer] cancelled — exiting.")
                raise
            except RedisError as exc:
                logger.error("[RedisStreamConsumer] unexpected loop error: %s", exc, exc_info=True)
                await self._sleep(shutdown_event, _POLL_INTERVAL)
            except SQLAlchemyError as exc:
                logger.error("[RedisStreamConsumer] database error: %s", exc, exc_info=True)
                await self._sleep(shutdown_event, _POLL_INTERVAL)
        logger.info("[RedisStreamConsumer] shutdown complete.")

    async def _consume_streams(self, shutdown_event: asyncio.Event) -> None:
        try:
            streams = await self._discover_streams()
            if not streams:
                await self._sleep(shutdown_event, _POLL_INTERVAL)
                return

            # Reclaim messages left in the PEL by a crashed/died consumer (H-3).
            for stream in streams:
                await self._reclaim_pending(stream, shutdown_event)

            results = await self._redis.xreadgroup(
                groupname=_CONSUMER_GROUP,
                consumername=_CONSUMER_NAME,
                streams={stream: ">" for stream in streams},
                count=_BATCH_SIZE,
                block=_BLOCK_MS,
            )

            if not results:
                return

            # P3-13: process EVERY message delivered by XREADGROUP, not just the
            # first.  XREADGROUP adds the whole batch to the PEL atomically, so
            # only acking messages[0] would strand the rest for 30s+ (idle-time
            # before XAUTOCLAIM reclaims them) and break low-latency delivery.
            for stream, messages in results:
                for msg_id, data in messages:
                    try:
                        await self._process_message(stream, msg_id, data)
                    except RateLimitedError as rl:
                        logger.warning(
                            "[RedisStreamConsumer] rate-limited on msg=%s; re-queueing and backing off %.1fs",
                            msg_id,
                            rl.retry_after,
                        )
                        await self._requeue_or_dead_letter(stream, msg_id, data)
                        await self._sleep(shutdown_event, float(rl.retry_after))
        except RedisError as exc:
            logger.warning("[RedisStreamConsumer] Redis unavailable — falling back to Postgres poll: %s", exc)
            await self._fallback_to_postgres()

    async def _reclaim_pending(self, stream: str, shutdown_event: asyncio.Event) -> None:
        """Reclaim PEL entries idle beyond a threshold (crashed consumers)."""
        try:
            _next_id, claimed, _raw = await self._redis.xautoclaim(
                stream,
                _CONSUMER_GROUP,
                _CONSUMER_NAME,
                min_idle_time=30000,
                start_id="0-0",
                count=50,
            )
            for _msg_id, data in claimed:
                logger.warning(
                    "[RedisStreamConsumer] reclaimed PEL msg=%s from stream=%s",
                    _msg_id,
                    stream,
                )
                try:
                    await self._process_message(stream, _msg_id, data)
                except RateLimitedError as rl:
                    await self._requeue_or_dead_letter(stream, _msg_id, data)
                    await self._sleep(shutdown_event, float(rl.retry_after))
        except RedisError as exc:
            logger.debug("[RedisStreamConsumer] PEL reclaim skipped for %s: %s", stream, exc)

    async def _discover_streams(self) -> list[str]:
        try:
            cursor = 0
            streams: list[str] = []
            while True:
                cursor, keys = await self._redis.scan(
                    cursor=cursor,
                    match=f"{_STREAM_PREFIX}*",
                    count=100,
                )
                streams.extend(keys)
                if cursor == 0:
                    break
            return streams
        except RedisError:
            return []

    async def _process_message(self, stream: str, msg_id: str, data: dict[str, Any]) -> None:
        # Redis (async client without decode_responses) returns stream fields as
        # a bytes-keyed / bytes-valued dict; normalize once so all lookups below
        # work in byte- and str-mode clients alike (P5.2 regression fix).
        if data and next(iter(data.keys()), "") is bytes:  # type: ignore[arg-type,comparison-overlap]
            data = {str(k, "utf-8"): str(v, "utf-8") if isinstance(v, bytes) else v for k, v in data.items()}  # type: ignore[arg-type]

        user_id = str(data.get("user_id", ""))
        book_id = str(data.get("book_id", ""))
        title = str(data.get("title", ""))
        author = str(data.get("author", ""))
        file_url = str(data.get("file_url", ""))
        legacy_file_id = str(data.get("legacy_file_id", ""))
        attempts_raw = data.get("attempts", "0")
        try:
            attempts = int(str(attempts_raw))
        except (TypeError, ValueError):
            attempts = 0

        handle: str | None = file_url or legacy_file_id
        if not handle:
            logger.error("[RedisStreamConsumer] msg=%s has no file_url/legacy_file_id — dead-lettering.", msg_id)
            await self._dead_letter(stream, msg_id, data, "no_file_handle")
            return

        try:
            caption, keyboard = await self._build_delivery_card(
                book_id=_safe_int(book_id) or 0,
                fallback_title=title,
                fallback_author=author,
            )
            await self._bot.send_document(
                chat_id=_safe_int(user_id) or 0,
                document=handle,
                caption=caption,
                reply_markup=keyboard,
                parse_mode="HTML",
            )
        except TelegramRetryAfter as exc:
            logger.warning("[RedisStreamConsumer] rate-limited; will sleep %ss", exc.retry_after)
            raise RateLimitedError(float(exc.retry_after)) from exc
        except TelegramForbiddenError:
            logger.warning("[RedisStreamConsumer] user=%s blocked the bot — dead-lettering.", user_id)
            await self._dead_letter(stream, msg_id, data, "user_blocked")
            await self._mark_failed_in_postgres(user_id, book_id)
            return
        except (TelegramBadRequest, TelegramNetworkError, Exception) as exc:
            attempts += 1
            if attempts >= _MAX_ATTEMPTS:
                logger.error(
                    "[RedisStreamConsumer] msg=%s exhausted %d attempts — dead-lettering: %s",
                    msg_id,
                    _MAX_ATTEMPTS,
                    exc,
                )
                data["attempts"] = str(attempts)
                await self._dead_letter(stream, msg_id, data, "max_retries_exceeded")
            else:
                logger.warning(
                    "[RedisStreamConsumer] msg=%s failed (attempt %d/%d): %s", msg_id, attempts, _MAX_ATTEMPTS, exc
                )
                data["attempts"] = str(attempts)
                await self._redis.xack(stream, _CONSUMER_GROUP, msg_id)
                await self._redis.xadd(stream, data, maxlen=5000)
            return

        await self._redis.xack(stream, _CONSUMER_GROUP, msg_id)
        await self._mark_request_fulfilled(UserId(str(user_id)), BookId(str(book_id)))
        await self._mark_delivered_in_postgres(user_id, book_id)
        logger.info(
            "[RedisStreamConsumer] delivered book_id=%s to user=%s (stream=%s msg=%s)", book_id, user_id, stream, msg_id
        )

    async def _dead_letter(self, source_stream: str, msg_id: str, data: dict[str, Any], reason: str) -> None:
        data["dead_letter_reason"] = reason
        data["source_stream"] = source_stream
        data["original_msg_id"] = msg_id
        await self._redis.xadd(_DEAD_LETTER_STREAM, data, maxlen=10000)
        await self._redis.xack(source_stream, _CONSUMER_GROUP, msg_id)
        logger.warning(
            "[RedisStreamConsumer] dead-lettered msg=%s reason=%s stream=%s",
            msg_id,
            reason,
            source_stream,
        )
        await self._report_dead_letter(data, reason)

    async def _report_dead_letter(self, data: dict[str, Any], reason: str) -> None:
        """Surface a dead-lettered message to Sentry + expose DLQ depth as a metric.

        A dead-lettered delivery is a silent data-loss signal (we acked the
        source message, nothing was delivered), so it must be visible to
        operators — L-34: the DLQ previously had no consumer or monitoring.
        """
        message = f"[RedisStreamConsumer] dead-lettered msg={data.get('original_msg_id', '?')} reason={reason}"
        if _HAS_PROMETHEUS and _DLQ_DEPTH is not None:
            try:
                depth = await self._redis.xlen(_DEAD_LETTER_STREAM)
                _DLQ_DEPTH.set(depth)
                # Lower-limit guard on (~): a non-empty DLQ means delivery is
                # broken; keep the metric disabled until it is actively scraped.
                # ``lower_limit_on`` is a private prometheus_client knob that no
                # longer exists in ≥0.25 — calling it unconditionally raised
                # AttributeError inside dead-letter reporting, turning a DLQ
                # event into a consumer crash. Guard it so newer clients skip.
                lower_limit_on = getattr(_DLQ_DEPTH, "lower_limit_on", None)
                if callable(lower_limit_on):
                    lower_limit_on(~_DLQ_DEPTH, only_if_used=True)
            except RedisError as exc:
                logger.debug("[RedisStreamConsumer] could not read DLQ depth: %s", exc)

        if _SENTRY_DSN:
            captured = False
            with contextlib.suppress(Exception):
                import sentry_sdk

                sentry_sdk.capture_message(
                    message,
                    level="warning",
                    extras={
                        "reason": reason,
                        "dead_letter_stream": _DEAD_LETTER_STREAM,
                        "source_stream": data.get("source_stream", ""),
                        "user_id": str(data.get("user_id", "")),
                        "book_id": str(data.get("book_id", "")),
                        "attempts": data.get("attempts", ""),
                    },
                )
                captured = True
            if captured:
                logger.info("[RedisStreamConsumer] dead-letter reported to Sentry (reason=%s)", reason)

    async def _fallback_to_postgres(self) -> None:
        try:
            async with self._session_factory() as session, session.begin():
                row = (
                    await session.execute(
                        _CLAIM_PENDING_SQL,
                        {"max_attempts": _MAX_ATTEMPTS},
                    )
                ).one_or_none()
                if row is None:
                    return

                await self._deliver_from_postgres(session, row)
        except SQLAlchemyError as exc:
            logger.warning("[RedisStreamConsumer] Postgres fallback error: %s", exc, exc_info=True)

    async def _deliver_from_postgres(self, session, row) -> None:
        outbox_id = row.id
        user_id = str(row.user_id)
        book_id = str(row.book_id)
        handle = row.file_url or row.legacy_file_id

        if not handle:
            await session.execute(_MARK_FAILED_SQL, {"outbox_id": outbox_id})
            return

        caption, keyboard = await self._build_delivery_card(
            book_id=_safe_int(book_id),
            fallback_title=row.title or "",
            fallback_author=row.author or "",
        )

        try:
            await self._bot.send_document(
                chat_id=_safe_int(user_id),
                document=handle,
                caption=caption,
                reply_markup=keyboard,
                parse_mode="HTML",
            )
        except (TelegramForbiddenError, TelegramBadRequest, TelegramNetworkError, Exception) as exc:
            logger.warning("[RedisStreamConsumer] Postgres fallback failed for outbox=%s: %s", outbox_id, exc)
            await session.execute(_MARK_FAILED_SQL, {"outbox_id": outbox_id})
            return

        # P3-15: mark the outbox row delivered in the fallback path too, else the
        # outbox poller would re-deliver the same book after Redis recovers.
        await session.execute(
            text(
                "UPDATE notification_outbox SET status = 'delivered', delivered_at = now(), "
                "attempts = attempts + 1 WHERE id = :outbox_id"
            ),
            {"outbox_id": outbox_id},
        )
        await self._mark_request_fulfilled(UserId(str(user_id)), BookId(str(book_id)))
        logger.info(
            "[RedisStreamConsumer] delivered via Postgres fallback outbox=%s user=%s",
            outbox_id,
            user_id,
        )

    async def _mark_failed_in_postgres(self, user_id: str, book_id: str) -> None:
        await self._update_outbox_status(user_id, book_id, "failed")

    async def _mark_delivered_in_postgres(self, user_id: str, book_id: str) -> None:
        """Mark the Postgres outbox row delivered so the poller won't re-send (H-2)."""
        await self._update_outbox_status(user_id, book_id, "delivered")

    async def _update_outbox_status(self, user_id: str, book_id: str, status: str) -> None:
        try:
            async with self._session_factory() as session:
                await session.execute(
                    text(
                        "UPDATE notification_outbox SET status = :status, delivered_at = now() "
                        "WHERE user_id = :uid AND book_id = :bid AND status = 'pending'"
                    ),
                    {"status": status, "uid": _safe_int(user_id), "bid": _safe_int(book_id)},
                )
                await session.commit()
        except Exception as exc:
            logger.warning("[RedisStreamConsumer] Failed to mark postgres delivery status=%s: %s", status, exc)

    async def _requeue_or_dead_letter(self, stream: str, msg_id: str, data: dict[str, Any]) -> None:
        """XACK the in-flight message and re-append it with incremented attempts (retry)."""
        attempts_raw = data.get("attempts", "0")
        try:
            attempts = int(str(attempts_raw)) + 1
        except (TypeError, ValueError):
            attempts = 1
        data["attempts"] = str(attempts)
        if attempts >= _MAX_ATTEMPTS:
            await self._dead_letter(stream, msg_id, data, "rate_limit_exhausted")
            return
        await self._redis.xack(stream, _CONSUMER_GROUP, msg_id)
        await self._redis.xadd(stream, data, maxlen=5000)

    async def _build_delivery_card(
        self,
        *,
        book_id: int,
        fallback_title: str,
        fallback_author: str,
    ) -> tuple[str, InlineKeyboardMarkup | None]:
        header = "\u0648\u0635\u0644 \u0643\u062a\u0627\u0628\u0643 \u0627\u0644\u0644\u064a \u0637\u0644\u0628\u062a\u0647! \ud83c\udf89"
        return await build_delivery_card(
            self._book_repo,
            self._category_repo,
            book_id=book_id,
            fallback_title=fallback_title,
            fallback_author=fallback_author,
            header=header,
        )

    async def _mark_request_fulfilled(self, user_id: UserId, book_id: BookId) -> None:
        await mark_request_fulfilled(self._request_repo, user_id, book_id, log_prefix="[RedisStreamConsumer]")

    @staticmethod
    async def _sleep(shutdown_event: asyncio.Event, seconds: float) -> None:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(shutdown_event.wait(), timeout=seconds)
