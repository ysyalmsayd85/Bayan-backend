"""SQLAlchemy-based outbox delivery consumer (S8).

Drains ``notification_outbox`` and delivers books to users via Telegram.
Uses ``SELECT … FOR UPDATE SKIP LOCKED`` via ``text()`` for per-row claiming.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging

from aiogram import Bot
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
)
from aiogram.types import InlineKeyboardMarkup
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.book_request_repo import BookRequestRepo
from application.ports.repositories.category_repo import CategoryRepo
from infrastructure.consumers.shared import RateLimitedError, build_delivery_card, mark_request_fulfilled
from infrastructure.database.engine import get_async_session_factory
from shared.ids import BookId, UserId
from shared.tracing import get_tracer, span

logger = logging.getLogger("zamzam.outbox_consumer")

_tracer = get_tracer("outbox.deliver")

try:
    from prometheus_client import Counter

    OUTBOX_DELIVERED_TOTAL = Counter(
        "bayan_outbox_delivered_total",
        "Outbox rows by delivery result",
        labelnames=["result"],
    )
except Exception:  # pragma: no cover - metrics are best-effort

    class _NoopCounter:
        def labels(self, **_labels: str) -> _NoopCounter:
            return self

        def inc(self, amount: int = 1) -> None: ...

    OUTBOX_DELIVERED_TOTAL = _NoopCounter()


_POLL_INTERVAL_SECONDS: float = 5.0
_BATCH_SIZE: int = 10
_MAX_ATTEMPTS: int = 5

_CLAIM_ONE_SQL = text("""
    SELECT id, user_id, book_id, title, author,
           file_url, legacy_file_id, attempts
    FROM notification_outbox
    WHERE status = 'pending'
    ORDER BY attempts ASC, created_at ASC
    LIMIT 1
    FOR UPDATE SKIP LOCKED
""")

_MARK_DELIVERED_SQL = text("""
    UPDATE notification_outbox
    SET status = 'delivered', delivered_at = now(), attempts = attempts + 1
    WHERE id = :outbox_id
""")

_MARK_RETRY_SQL = text("""
    UPDATE notification_outbox
    SET attempts = attempts + 1
    WHERE id = :outbox_id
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


class OutboxDeliveryConsumer:
    """Polls ``notification_outbox`` and delivers books to users via Telegram."""

    def __init__(
        self,
        bot: Bot,
        request_repo: BookRequestRepo,
        book_repo: BookRepo | None = None,
        category_repo: CategoryRepo | None = None,
    ) -> None:
        self._bot = bot
        self._request_repo = request_repo
        self._book_repo = book_repo
        self._category_repo = category_repo
        self._session_factory = get_async_session_factory()

    async def run(self, shutdown_event: asyncio.Event) -> None:
        logger.info(
            "[OutboxConsumer] started (batch=%d, interval=%.1fs)",
            _BATCH_SIZE,
            _POLL_INTERVAL_SECONDS,
        )
        while not shutdown_event.is_set():
            try:
                handled = await self._drain_once()
                if handled >= _BATCH_SIZE:
                    continue
            except RateLimitedError as rl:
                await self._sleep(shutdown_event, float(rl.retry_after))
                continue
            except asyncio.CancelledError:
                logger.info("[OutboxConsumer] cancelled — exiting.")
                raise
            except RedisError as exc:
                logger.error("[OutboxConsumer] unexpected loop error: %s", exc, exc_info=True)
            except SQLAlchemyError as exc:
                logger.error("[OutboxConsumer] database error: %s", exc, exc_info=True)
            await self._sleep(shutdown_event, _POLL_INTERVAL_SECONDS)
        logger.info("[OutboxConsumer] shutdown complete.")

    async def _drain_once(self) -> int:
        handled = 0
        for _ in range(_BATCH_SIZE):
            async with self._session_factory() as session:
                row = (await session.execute(_CLAIM_ONE_SQL)).one_or_none()
                if row is None:
                    break
                await self._process_row(session, row)
            handled += 1
        return handled

    async def _process_row(self, session, row) -> None:
        outbox_id = row.id
        user_id = str(row.user_id)
        book_id = str(row.book_id)
        handle: str | None = row.file_url or row.legacy_file_id
        attempts = int(row.attempts)

        with span(
            _tracer,
            "outbox.deliver",
            {
                "outbox_id": str(outbox_id),
                "user_id": user_id,
                "book_id": book_id,
                "attempt": attempts,
            },
        ) as s:
            await self._process_row_inner(session, row, s, outbox_id, user_id, book_id, handle, attempts)

    async def _process_row_inner(
        self,
        session,
        row,
        s,
        outbox_id,
        user_id,
        book_id,
        handle,
        attempts,
    ) -> None:
        if not handle:
            logger.error("[OutboxConsumer] row=%s has no file_url/legacy_file_id — marking failed.", outbox_id)
            await session.execute(_MARK_FAILED_SQL, {"outbox_id": outbox_id})
            await session.commit()
            OUTBOX_DELIVERED_TOTAL.labels(result="skipped").inc()
            return

        caption, keyboard = await self._build_delivery_card(
            book_id=_safe_int(book_id) or 0,
            fallback_title=row.title or "",
            fallback_author=row.author or "",
        )

        try:
            await self._bot.send_document(
                chat_id=_safe_int(user_id) or 0,
                document=handle,
                caption=caption,
                reply_markup=keyboard,
                parse_mode="HTML",
            )
        except TelegramRetryAfter as exc:
            # Persist the retry so the head-of-line row is de-prioritised (M-1),
            # then surface to run() for backoff.
            await session.execute(_MARK_RETRY_SQL, {"outbox_id": outbox_id})
            await session.commit()
            logger.warning("[OutboxConsumer] rate-limited; will sleep %ss", exc.retry_after)
            OUTBOX_DELIVERED_TOTAL.labels(result="rate_limited").inc()
            raise RateLimitedError(float(exc.retry_after)) from exc
        except TelegramForbiddenError:
            logger.warning("[OutboxConsumer] user=%s blocked the bot — marking failed.", user_id)
            await session.execute(_MARK_FAILED_SQL, {"outbox_id": outbox_id})
            await session.commit()
            OUTBOX_DELIVERED_TOTAL.labels(result="blocked").inc()
            s.set_attribute("outbox.result", "blocked")
            return
        except (TelegramBadRequest, TelegramNetworkError) as exc:
            OUTBOX_DELIVERED_TOTAL.labels(result="failed").inc()
            await self._handle_transient_failure(session, outbox_id, attempts, exc)
            await session.commit()
            s.set_attribute("outbox.result", "failed")
            return
        except Exception as exc:
            OUTBOX_DELIVERED_TOTAL.labels(result="failed").inc()
            await self._handle_transient_failure(session, outbox_id, attempts, exc)
            await session.commit()
            s.set_attribute("outbox.result", "failed")
            return

        await session.execute(_MARK_DELIVERED_SQL, {"outbox_id": outbox_id})
        await session.commit()
        OUTBOX_DELIVERED_TOTAL.labels(result="delivered").inc()
        s.set_attribute("outbox.result", "delivered")
        try:
            await self._mark_request_fulfilled(UserId(str(user_id)), BookId(str(book_id)))
        except Exception as exc:
            logger.warning(
                "[OutboxConsumer] outbox=%s delivered but failed to mark request FULFILLED: %s",
                outbox_id,
                exc,
            )
        logger.info("[OutboxConsumer] delivered book_id=%s to user=%s (outbox=%s)", book_id, user_id, outbox_id)

    async def _handle_transient_failure(self, session, outbox_id: str, attempts: int, exc: Exception) -> None:
        if attempts + 1 >= _MAX_ATTEMPTS:
            logger.error("[OutboxConsumer] outbox=%s exhausted %d attempts — failed: %s", outbox_id, _MAX_ATTEMPTS, exc)
            await session.execute(_MARK_FAILED_SQL, {"outbox_id": outbox_id})
        else:
            logger.warning(
                "[OutboxConsumer] outbox=%s delivery failed (attempt %d/%d) — will retry: %s",
                outbox_id,
                attempts + 1,
                _MAX_ATTEMPTS,
                exc,
            )
            await session.execute(_MARK_RETRY_SQL, {"outbox_id": outbox_id})

    async def _build_delivery_card(
        self, *, book_id: int, fallback_title: str, fallback_author: str
    ) -> tuple[str, InlineKeyboardMarkup | None]:
        header = "وصل كتابك اللي طلبته! 🎉"
        return await build_delivery_card(
            self._book_repo,
            self._category_repo,
            book_id=book_id,
            fallback_title=fallback_title,
            fallback_author=fallback_author,
            header=header,
        )

    async def _mark_request_fulfilled(self, user_id: UserId, book_id: BookId) -> None:
        await mark_request_fulfilled(self._request_repo, user_id, book_id, log_prefix="[OutboxConsumer]")

    @staticmethod
    async def _sleep(shutdown_event: asyncio.Event, seconds: float) -> None:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(shutdown_event.wait(), timeout=seconds)
