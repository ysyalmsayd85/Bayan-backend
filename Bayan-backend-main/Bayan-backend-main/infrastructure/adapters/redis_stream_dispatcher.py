"""Redis Stream notification dispatcher with Postgres fallback.

SAAS TRANSFORMATION — Phase 2, S11.2 / S11.5
─────────────────────────────────────────────
Dual-write adapter that implements ``NotificationDispatchPort`` by:
  1. Writing each intent to the appropriate Redis Stream
     (``notifications:tenant:{tenant_id}``).
  2. Delegating to the Postgres-backed ``SqlalchemyNotificationDispatcher``
     as a durable fallback.

Consumer group reads from Redis FIRST; if the stream consumer has not yet
delivered, a subsequent poll of the Postgres outbox drains any leftovers.
This guarantees at-least-once delivery while reducing latency from 2-10 s
(poll) to < 500 ms (push via Redis Stream).
"""

from __future__ import annotations

import logging
import time
import uuid
from typing import TYPE_CHECKING

from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from application.ports.external.notification_dispatch_port import NotificationDispatchPort
from application.ports.repositories.notification_repo import NotificationRepo
from application.use_cases.notify_user_use_case import NotificationIntent
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result
from shared.tracing import get_tracer, span

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from application.ports.external.push_sender_port import PushSender

logger = logging.getLogger(__name__)

_STREAM_PREFIX = "notifications:tenant:"
_MAX_RETRIES = 3

_tracer = get_tracer("outbox.dispatcher")

try:
    from prometheus_client import Counter, Histogram

    OUTBOX_DISPATCHED_TOTAL = Counter(
        "bayan_outbox_dispatched_total",
        "Notification outbox dispatches by channel and result",
        labelnames=["channel", "result"],
    )
    OUTBOX_REDIS_DURATION = Histogram(
        "bayan_outbox_redis_write_seconds",
        "Latency of the Redis Stream write",
        buckets=(0.0005, 0.001, 0.0025, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25),
    )
except Exception:  # pragma: no cover - metrics are best-effort

    class _NoopCounter:
        def labels(self, **_labels: str) -> _NoopCounter:
            return self

        def inc(self, amount: int = 1) -> None: ...

    class _NoopHistogram:
        def labels(self, **_labels: str) -> _NoopHistogram:
            return self

        def observe(self, _value: float) -> None: ...

    OUTBOX_DISPATCHED_TOTAL = _NoopCounter()
    OUTBOX_REDIS_DURATION = _NoopHistogram()


def _safe_int(value: object) -> int | None:
    """Best-effort coercion to int; returns None for non-numeric ids."""
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


class RedisStreamNotificationDispatcher(NotificationDispatchPort):
    """Dual-write dispatcher: Redis Stream + Postgres outbox fallback.

    Every ``dispatch()`` call writes each intent to the per-tenant Redis
    Stream AND to the ``notification_outbox`` table.  The bot-side
    ``RedisStreamDeliveryConsumer`` reads from the stream for low-latency
    delivery; the existing ``OutboxDeliveryConsumer`` drains the Postgres
    table as a safety net.
    """

    def __init__(
        self,
        redis: Redis,
        session_factory: async_sessionmaker,
        notification_repo: NotificationRepo | None = None,
        push_sender: PushSender | None = None,
    ) -> None:
        self._redis = redis
        self._session_factory = session_factory
        self._notification_repo = notification_repo
        self._push_sender = push_sender

    async def dispatch(self, intents: list[NotificationIntent]) -> Result[int, AppError]:
        if not intents:
            return Ok(0)

        # A4: consult each recipient's notification_preferences and drop
        # intents whose channel/category is disabled — this single filter
        # guards every downstream transport (Redis stream → Telegram/WS,
        # Postgres outbox, and the in-app notification row).
        if self._notification_repo is not None:
            intents = await self._filter_preferences(intents)
            if not intents:
                return Ok(0)

        with span(
            _tracer,
            "outbox.enqueue",
            {"intent_count": len(intents)},
        ) as s:
            written = 0
            for intent in intents:
                try:
                    await self._write_to_redis(intent)
                except RedisError as exc:
                    OUTBOX_DISPATCHED_TOTAL.labels(channel="redis", result="error").inc()
                    logger.warning(
                        "[RedisStreamDispatcher] Redis write failed for user=%s book=%s: %s",
                        intent.user_id,
                        intent.book_id,
                        exc,
                    )

            inserted = await self._write_to_postgres(intents)
            if isinstance(inserted, Err):
                s.set_attribute("outbox.postgres_status", "error")
                return inserted

            written += inserted.unwrap()

            notif_result = await self._write_user_notifications(intents)
            if isinstance(notif_result, Err):
                logger.warning(
                    "[RedisStreamDispatcher] User notification write failed (non-fatal): %s",
                    notif_result.unwrap_err(),
                )

            # F5: fan out a Web Push alongside the in-app row (best-effort).
            if self._push_sender is not None:
                for intent in intents:
                    try:
                        await self._push_sender.send(
                            intent.user_id,
                            title=intent.title or "Bayan",
                            body=f"Book '{intent.title}' by {intent.author} is now available",
                            payload={
                                "book_id": str(intent.book_id),
                                "notification_type": intent.notification_type or "book_available",
                            },
                            url=f"/books/{intent.book_id}",
                        )
                    except Exception as exc:
                        logger.warning(
                            "[RedisStreamDispatcher] push send failed for user=%s: %s",
                            intent.user_id,
                            exc,
                        )

            OUTBOX_DISPATCHED_TOTAL.labels(channel="postgres", result="ok").inc(inserted.unwrap())
            s.set_attribute("outbox.postgres_status", "ok")
            s.set_attribute("outbox.written", written)
            return Ok(written)

    async def _filter_preferences(self, intents: list[NotificationIntent]) -> list[NotificationIntent]:
        """Return only intents whose notification type is not disabled by the recipient.

        Default (no preference row) means the channel is ENABLED (opt-out model).
        Preferences are cached per user within this dispatch call to avoid
        repeated queries for the same recipient.
        """
        # Map of user_id -> set of disabled notification types.
        disabled_cache: dict[UserId, set[str]] = {}
        allowed: list[NotificationIntent] = []

        for intent in intents:
            ntype = intent.notification_type or "book_available"
            disabled = disabled_cache.get(intent.user_id)
            if disabled is None:
                disabled = await self._load_disabled_types(intent.user_id)
                disabled_cache[intent.user_id] = disabled

            if ntype in disabled:
                logger.info(
                    "[RedisStreamDispatcher] skipping notification for user=%s type=%s (opted out)",
                    intent.user_id,
                    ntype,
                )
                continue
            allowed.append(intent)

        return allowed

    async def _load_disabled_types(self, user_id: UserId) -> set[str]:
        """Load the set of notification types the user has explicitly disabled."""
        if self._notification_repo is None:
            return set()
        result = await self._notification_repo.get_preferences(user_id)
        if result.is_err():
            logger.warning(
                "[RedisStreamDispatcher] preference lookup failed for user=%s (defaulting to enabled): %s",
                user_id,
                result.unwrap_err(),
            )
            return set()
        return {p.type for p in result.unwrap() if p.enabled is False}

    async def _write_to_redis(self, intent: NotificationIntent) -> None:
        tenant_id = intent.tenant_id
        stream = f"{_STREAM_PREFIX}{tenant_id or 'default'}"
        message_id = uuid.uuid4().hex

        payload: dict[str, str | int | float] = {
            "message_id": message_id,
            "user_id": str(intent.user_id),
            "book_id": str(intent.book_id),
            "notification_type": intent.notification_type or "book_available",
            "title": intent.title or "",
            "author": intent.author or "",
            "file_url": intent.file_url or "",
            "legacy_file_id": intent.legacy_file_id or "",
            "requested_lang": intent.requested_lang or "ar",
            "found_lang": intent.found_lang or "ar",
            "attempts": "0",
        }

        started = time.monotonic()
        try:
            with span(_tracer, "outbox.redis_write", {"stream": stream}):
                await self._redis.xadd(stream, payload, maxlen=5000)
        finally:
            OUTBOX_REDIS_DURATION.observe(time.monotonic() - started)
        OUTBOX_DISPATCHED_TOTAL.labels(channel="redis", result="ok").inc()

    async def _write_user_notifications(self, intents: list[NotificationIntent]) -> Result[int, AppError]:
        from infrastructure.database.notification_models import NotificationModel

        written = 0
        try:
            async with self._session_factory() as session:
                for intent in intents:
                    session.add(
                        NotificationModel(
                            id=uuid.uuid4().hex,
                            user_id=str(intent.user_id),
                            type=intent.notification_type or "book_available",
                            title=intent.title or "",
                            body=f"Book '{intent.title}' by {intent.author} is now available",
                            is_read=False,
                            payload={
                                "book_id": str(intent.book_id),
                                "file_url": intent.file_url or "",
                                "author": intent.author or "",
                            },
                        )
                    )
                    written += 1
                await session.commit()
        except SQLAlchemyError as exc:
            logger.error(
                "[RedisStreamDispatcher] User notification write error: %s",
                exc,
                exc_info=True,
            )
            return Err(AppError.UNAVAILABLE)
        return Ok(written)

    async def _write_to_postgres(self, intents: list[NotificationIntent]) -> Result[int, AppError]:
        from sqlalchemy import select, tuple_

        from infrastructure.database.orm_models import NotificationOutboxModel

        inserted = 0
        try:
            async with self._session_factory() as session:
                # L-21: resolve ids up front and run a single batched existence
                # check instead of issuing one SELECT per intent (N+1).
                keyed: list[tuple[int, int, NotificationIntent]] = []
                for intent in intents:
                    uid = _safe_int(intent.user_id)
                    bid = _safe_int(intent.book_id)
                    if uid is None or bid is None:
                        logger.warning(
                            "[RedisStreamDispatcher] skipping postgres outbox for non-numeric ids "
                            "user=%s book=%s (stream path used instead)",
                            intent.user_id,
                            intent.book_id,
                        )
                        continue
                    keyed.append((uid, bid, intent))

                if keyed:
                    pairs = tuple_(
                        NotificationOutboxModel.user_id,
                        NotificationOutboxModel.book_id,
                    ).in_([(uid, bid) for uid, bid, _i in keyed])
                    existing = await session.execute(
                        select(NotificationOutboxModel.user_id, NotificationOutboxModel.book_id).where(
                            pairs, NotificationOutboxModel.status == "pending"
                        )
                    )
                    pending = {(row.user_id, row.book_id) for row in existing.all()}
                else:
                    pending = set()

                for uid, bid, intent in keyed:
                    if (uid, bid) in pending:
                        continue

                    session.add(
                        NotificationOutboxModel(
                            id=uuid.uuid4().hex,
                            user_id=uid,
                            book_id=bid,
                            title=intent.title or "",
                            author=intent.author or "",
                            file_url=intent.file_url,
                            legacy_file_id=intent.legacy_file_id,
                            requested_lang=intent.requested_lang or "ar",
                            found_lang=intent.found_lang or "ar",
                            status="pending",
                            tenant_id=intent.tenant_id or "00000000000000000000000000000000",
                        )
                    )
                    inserted += 1
                await session.commit()
        except SQLAlchemyError as exc:
            logger.error(
                "[RedisStreamDispatcher] Postgres write error: %s",
                exc,
                exc_info=True,
            )
            return Err(AppError.UNAVAILABLE)

        return Ok(inserted)
