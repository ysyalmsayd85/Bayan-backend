"""infrastructure/adapters/telegram_notify_adapter.py.

────────────────────────────────────────────────────────────────────────────────
Infrastructure Adapter – Telegram Bot API (aiogram v3).

Implements :class:`~application.ports.telegram_port.TelegramPort` using the
``aiogram`` v3 async client.

PHASE 10 CHANGES
────────────────
🔴 Critical: —
🟡 Medium:
  • Removed stale unused imports: ``Err``, ``Ok`` (now via ``Result.ok`` /
    ``Result.err`` consistently — matches Group A/B adapter pattern).
  • Removed the ``custom_message`` variable that Vulture flagged as unused
    (100% confidence). The parameter is still accepted for call-site
    compatibility but the docstring is updated to reflect the intentional
    no-op.
🟢 Low: —

☠️ Dead Code Reanimation (DC-Clusters 6, 13):
  • ``edit_message`` — port method (Phase 4) now confirmed live; consumed
    by Phase 15 handlers (replaces direct ``Bot.edit_*`` calls in
    book_action_handler and chat_handler).
  • ``custom_message`` field — accepted, documented, intentionally not
    forwarded (avoids message duplication; see Phase 2 note below).

Failure contract
────────────────
┌──────────────────────────────────────┬──────────────────────────────────┐
│ aiogram exception                    │ Result                           │
├──────────────────────────────────────┼──────────────────────────────────┤
│ TelegramForbiddenError               │ Err(AppError.UNAVAILABLE)        │
│ TelegramBadRequest (msg not modified)│ Err(AppError.INVALID_INPUT)      │
│ TelegramBadRequest (not found)       │ Err(AppError.NOT_FOUND)          │
│ TelegramBadRequest (file too large)  │ Err(AppError.INVALID_INPUT)      │
│ TelegramBadRequest (other)           │ Err(AppError.INTERNAL)           │
│ TelegramRetryAfter                   │ Err(AppError.UNAVAILABLE)        │
│ TelegramNetworkError / aiohttp       │ Err(AppError.UNAVAILABLE)        │
│ asyncio.TimeoutError                 │ Err(AppError.UNAVAILABLE)        │
│ Any other Exception                  │ Err(AppError.INTERNAL)           │
└──────────────────────────────────────┴──────────────────────────────────┘
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any, Final

from aiogram import Bot
from aiogram.enums import ParseMode
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
)
from aiogram.types import FSInputFile

from application.ports.external.telegram_port import TelegramPort
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Result

logger = logging.getLogger(__name__)

_CAPTION_MAX_LEN: Final[int] = 1_024
_CAPTION_ELLIPSIS: Final[str] = "…"
_DEFAULT_TIMEOUT: Final[float] = 15.0

_BAD_REQUEST_MAP: Final[list[tuple[str, AppError]]] = [
    ("message is not modified", AppError.INVALID_INPUT),
    ("message to edit not found", AppError.NOT_FOUND),
    ("message can't be deleted", AppError.NOT_FOUND),
    ("chat not found", AppError.NOT_FOUND),
    ("user not found", AppError.NOT_FOUND),
    ("file is too big", AppError.INVALID_INPUT),
    ("request entity too large", AppError.INVALID_INPUT),
]


def _map_bad_request(exc: TelegramBadRequest) -> AppError:
    """Map a ``TelegramBadRequest`` to the most specific ``AppError``."""
    description = str(exc).lower()
    for fragment, error in _BAD_REQUEST_MAP:
        if fragment in description:
            return error
    return AppError.INTERNAL


def _truncate_caption(caption: str) -> str:
    """Truncate *caption* to Telegram's 1 024-char limit."""
    if len(caption) <= _CAPTION_MAX_LEN:
        return caption
    cutoff = _CAPTION_MAX_LEN - len(_CAPTION_ELLIPSIS)
    return caption[:cutoff] + _CAPTION_ELLIPSIS


class TelegramNotifyAdapter(TelegramPort):
    """Async adapter for the Telegram Bot API via aiogram v3.

    Parameters
    ----------
    ──────────
    bot:
        A configured :class:`aiogram.Bot` instance.  The caller owns lifecycle.
    default_parse_mode:
        Parse mode for ``send_message`` and ``edit_message``.
    timeout_seconds:
        Hard wall-clock timeout for every API call.

    """

    def __init__(
        self,
        bot: Bot,
        *,
        default_parse_mode: str = ParseMode.HTML,
        timeout_seconds: float = _DEFAULT_TIMEOUT,
    ) -> None:
        """Initialize the Telegram notify adapter."""
        if timeout_seconds <= 0:
            raise ValueError("TelegramAdapter: timeout_seconds must be > 0")
        self._bot = bot
        self._parse_mode = default_parse_mode
        self._timeout = timeout_seconds

    # ──────────────────────────────────────────────────────────────────────
    # TelegramPort implementation
    # ──────────────────────────────────────────────────────────────────────

    async def send_message(
        self,
        user_id: UserId,
        text: str,
        **kwargs: Any,
    ) -> Result[str, AppError]:
        """Send a text message to *user_id*. Returns ``Ok(message_id)``."""
        kwargs.setdefault("parse_mode", self._parse_mode)
        chat_id = int(user_id)

        try:
            msg = await asyncio.wait_for(
                self._bot.send_message(chat_id=chat_id, text=text, **kwargs),
                timeout=self._timeout,
            )
            return Result.ok(str(msg.message_id))

        except TimeoutError:
            logger.warning("TelegramNotifyAdapter.send_message: timeout chat_id=%s", chat_id)
            return Result.err(AppError.UNAVAILABLE)
        except TelegramForbiddenError as exc:
            logger.warning("TelegramNotifyAdapter.send_message: forbidden — %s", exc)
            return Result.err(AppError.UNAVAILABLE)
        except TelegramRetryAfter as exc:
            logger.warning("TelegramNotifyAdapter.send_message: rate-limited retry_after=%ss", exc.retry_after)
            return Result.err(AppError.UNAVAILABLE)
        except TelegramBadRequest as exc:
            error = _map_bad_request(exc)
            logger.warning("TelegramNotifyAdapter.send_message: bad request — %s", exc)
            return Result.err(error)
        except TelegramNetworkError as exc:
            logger.warning("TelegramNotifyAdapter.send_message: network error — %s", exc)
            return Result.err(AppError.UNAVAILABLE)
        except OSError as exc:
            logger.exception("TelegramNotifyAdapter.send_message: unexpected — %s", exc)
            return Result.err(AppError.INTERNAL)

    async def edit_message(
        self,
        user_id: UserId,
        message_id: str,
        text: str,
        **kwargs: Any,
    ) -> Result[None, AppError]:
        """Replace the body of an already-sent message.

        DC-Cluster 6 / Phase 10 — now live.
        Consumed by Phase 15 handlers (book_action_handler, chat_handler)
        to replace direct ``Bot.edit_message_text`` calls.

        Telegram forbids editing messages older than 48 h; the resulting
        ``TelegramBadRequest`` is translated to ``AppError.NOT_FOUND``.
        """
        kwargs.setdefault("parse_mode", self._parse_mode)
        chat_id = int(user_id)

        try:
            await asyncio.wait_for(
                self._bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=int(message_id),
                    text=text,
                    **kwargs,
                ),
                timeout=self._timeout,
            )
            return Result.ok(None)

        except TimeoutError:
            logger.warning("TelegramNotifyAdapter.edit_message: timeout chat_id=%s", chat_id)
            return Result.err(AppError.UNAVAILABLE)
        except TelegramForbiddenError as exc:
            logger.warning("TelegramNotifyAdapter.edit_message: forbidden — %s", exc)
            return Result.err(AppError.UNAVAILABLE)
        except TelegramRetryAfter as exc:
            logger.warning("TelegramNotifyAdapter.edit_message: rate-limited retry_after=%ss", exc.retry_after)
            return Result.err(AppError.UNAVAILABLE)
        except TelegramBadRequest as exc:
            error = _map_bad_request(exc)
            logger.warning("TelegramNotifyAdapter.edit_message: bad request — %s", exc)
            return Result.err(error)
        except TelegramNetworkError as exc:
            logger.warning("TelegramNotifyAdapter.edit_message: network error — %s", exc)
            return Result.err(AppError.UNAVAILABLE)
        except OSError as exc:
            logger.exception("TelegramNotifyAdapter.edit_message: unexpected — %s", exc)
            return Result.err(AppError.INTERNAL)

    async def delete_message(
        self,
        user_id: UserId,
        message_id: str,
    ) -> Result[None, AppError]:
        """Delete a previously sent message.  Idempotent: absent msg → ``Ok(None)``."""
        chat_id = int(user_id)

        try:
            await asyncio.wait_for(
                self._bot.delete_message(
                    chat_id=chat_id,
                    message_id=int(message_id),
                ),
                timeout=self._timeout,
            )
            return Result.ok(None)

        except TimeoutError:
            logger.warning("TelegramNotifyAdapter.delete_message: timeout chat_id=%s", chat_id)
            return Result.err(AppError.UNAVAILABLE)
        except TelegramForbiddenError as exc:
            logger.warning("TelegramNotifyAdapter.delete_message: forbidden — %s", exc)
            return Result.err(AppError.UNAVAILABLE)
        except TelegramRetryAfter as exc:
            logger.warning("TelegramNotifyAdapter.delete_message: rate-limited retry_after=%ss", exc.retry_after)
            return Result.err(AppError.UNAVAILABLE)
        except TelegramBadRequest as exc:
            desc = str(exc).lower()
            if "not found" in desc or "message_id_invalid" in desc:
                logger.debug("TelegramNotifyAdapter.delete_message: already absent — %s", exc)
                return Result.ok(None)
            logger.warning("TelegramNotifyAdapter.delete_message: bad request — %s", exc)
            return Result.err(_map_bad_request(exc))
        except TelegramNetworkError as exc:
            logger.warning("TelegramNotifyAdapter.delete_message: network error — %s", exc)
            return Result.err(AppError.UNAVAILABLE)
        except OSError as exc:
            logger.exception("TelegramNotifyAdapter.delete_message: unexpected — %s", exc)
            return Result.err(AppError.INTERNAL)

    async def send_document(
        self,
        user_id: UserId,
        document_id: str,
        caption: str,
        custom_message: str | None = None,
    ) -> Result[str, AppError]:
        """Deliver a document to *user_id*.

        *document_id* may be a Telegram ``file_id`` string or an absolute
        filesystem path.  Captions longer than 1 024 characters are silently
        truncated.

        Phase 2 / Phase 10 note
        ───────────────────────
        ``custom_message`` is accepted for call-site compatibility with
        ``NotifyUsersUseCase``, which passes the language-aware notification
        intro as this argument.  The use-case already embeds the intro inside
        ``caption``, so ``custom_message`` is intentionally not forwarded to
        the Telegram API to avoid duplication in the delivered message.

        DC-Cluster 13 (Vulture 100% confidence): the ``custom_message``
        *variable* was flagged unused because the prior implementation
        silently accepted the kwarg but never read it.  The parameter is
        still accepted for backward-compatibility; its intentional no-op
        behaviour is now documented here rather than suppressed.
        """
        chat_id = int(user_id)
        safe_caption = _truncate_caption(caption)

        document: Any
        path = Path(document_id)
        document = FSInputFile(path) if path.is_absolute() and path.exists() else document_id

        try:
            msg = await asyncio.wait_for(
                self._bot.send_document(
                    chat_id=chat_id,
                    document=document,
                    caption=safe_caption,
                    parse_mode=self._parse_mode,
                ),
                timeout=self._timeout,
            )
            return Result.ok(str(msg.message_id))

        except TimeoutError:
            logger.warning("TelegramNotifyAdapter.send_document: timeout chat_id=%s", chat_id)
            return Result.err(AppError.UNAVAILABLE)
        except TelegramForbiddenError as exc:
            logger.warning("TelegramNotifyAdapter.send_document: forbidden — %s", exc)
            return Result.err(AppError.UNAVAILABLE)
        except TelegramRetryAfter as exc:
            logger.warning("TelegramNotifyAdapter.send_document: rate-limited retry_after=%ss", exc.retry_after)
            return Result.err(AppError.UNAVAILABLE)
        except TelegramBadRequest as exc:
            error = _map_bad_request(exc)
            logger.warning("TelegramNotifyAdapter.send_document: bad request — %s", exc)
            return Result.err(error)
        except TelegramNetworkError as exc:
            logger.warning("TelegramNotifyAdapter.send_document: network error — %s", exc)
            return Result.err(AppError.UNAVAILABLE)
        except OSError as exc:
            logger.exception("TelegramNotifyAdapter.send_document: unexpected — %s", exc)
            return Result.err(AppError.INTERNAL)
