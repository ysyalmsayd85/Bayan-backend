"""Outbound Port — Telegram Messaging Gateway.

application/ports/external/telegram_port.py
──────────────────────────────────────────────────────────────────────────────

Defines the *pure interface* that any Telegram adapter must satisfy.
No implementation details leak into this module: no HTTP clients, no
third-party SDKs, no I/O.  Adapters live in
``infrastructure/adapters/``.

Phase 4 changes
───────────────
* ☠️ DC-Cluster 6 — ``edit_message`` is formally a canonical port
  method (consumed by Phase 15 handlers, which will replace direct
  ``Bot.edit_*`` calls).
* Docstrings normalised to reference concrete ``AppError`` values
  consistent with Phase 0 (``UNAVAILABLE``, ``RATE_LIMITED``,
  ``NOT_FOUND``, ``INVALID_INPUT``, ``FORBIDDEN``, ``INTERNAL``)
  rather than concept-named exception aliases.

Architectural contract
──────────────────────
* Protocol (structural sub-typing) — adapters need not explicitly
  inherit; duck-typing is sufficient.
* All fallible operations return ``Result[T, AppError]`` (railway-
  oriented programming).  Callers must pattern-match / unwrap
  explicitly — exceptions are never raised across the port boundary.
* ``UserId`` is the canonical domain scalar; ``str`` message IDs are
  the Telegram platform identifier (Telegram uses integer message IDs
  internally, but we surface them as ``str`` to remain platform-
  agnostic at the port level).
* ``**kwargs`` slots are intentional escape hatches for optional
  Telegram parameters (``reply_markup``, ``parse_mode``, etc.) that
  use-cases may forward without the port needing to enumerate every
  option.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from shared.errors import AppError
from shared.ids import UserId
from shared.result import Result

__all__ = ["TelegramPort"]


@runtime_checkable
class TelegramPort(Protocol):
    """Outbound port for all Telegram Bot API interactions.

    Implementations
    ───────────────
    ``infrastructure.adapters.telegram_notify_adapter.TelegramNotifyAdapter``
        Production adapter backed by ``aiogram`` v3 / ``httpx``.

    ``tests.fakes.fake_telegram.FakeTelegram``
        In-memory fake used in unit and integration tests.
    """

    # ──────────────────────────────────────────────────────────────────────
    # Messaging primitives
    # ──────────────────────────────────────────────────────────────────────

    async def send_message(
        self,
        user_id: UserId,
        text: str,
        **kwargs: object,
    ) -> Result[str, AppError]:
        """Send a text message to *user_id*.

        Parameters
        ----------
        ──────────
        user_id:
            Domain identity of the recipient.
        text:
            UTF-8 message body (plain text, HTML, or Markdown depending
            on ``parse_mode`` forwarded via ``**kwargs``).  Must be
            non-empty.
        **kwargs:
            Optional Telegram parameters forwarded verbatim to the
            adapter, e.g. ``parse_mode``, ``reply_markup``,
            ``disable_notification``.

        Returns
        -------
        ───────
        ``Ok(str)``
            Platform message identifier of the successfully sent
            message.

        ``Err(AppError)``
            - ``AppError.INVALID_INPUT`` — *text* empty or malformed
              ``parse_mode`` payload.
            - ``AppError.NOT_FOUND``     — chat or user not found.
            - ``AppError.FORBIDDEN``     — bot blocked / kicked by the
              user.
            - ``AppError.RATE_LIMITED``  — Telegram throttled the bot.
            - ``AppError.UNAVAILABLE``   — network error or timeout.
            - ``AppError.INTERNAL``      — unexpected, non-retryable
              failure.

        """
        ...

    async def edit_message(
        self,
        user_id: UserId,
        message_id: str,
        text: str,
        **kwargs: object,
    ) -> Result[None, AppError]:
        """Replace the body of an already-sent message.

        Phase 4 — DC-Cluster 6 activation
        ──────────────────────────────────
        Phase 15 handlers (book_action_handler, chat_handler) will
        consume this method directly through the port instead of
        calling ``Bot.edit_message_text`` from the underlying
        ``aiogram`` instance.

        Parameters
        ----------
        ──────────
        user_id:
            Owner of the chat in which the message lives.
        message_id:
            Platform identifier returned by a prior ``send_message``
            call.
        text:
            Replacement body.  Must be non-empty.
        **kwargs:
            Optional Telegram parameters (``parse_mode``,
            ``reply_markup``, …).

        Returns
        -------
        ───────
        ``Ok(None)``
            Edit applied successfully.  Adapters MAY return ``Ok(None)``
            for the upstream "message is not modified" condition since
            it is a benign no-op rather than a real failure.

        ``Err(AppError)``
            - ``AppError.NOT_FOUND``    — *message_id* unknown or older
              than 48 h (Telegram bot edit-window limit).
            - ``AppError.INVALID_INPUT``— malformed payload or
              ``parse_mode`` failure.
            - ``AppError.FORBIDDEN``    — bot lacks permission to edit
              in this chat.
            - ``AppError.UNAVAILABLE``  — network / timeout failure.
            - ``AppError.INTERNAL``     — unexpected, non-retryable
              failure.

        Notes
        -----
        ─────
        Telegram forbids editing messages older than 48 hours for
        bots.  Adapters MUST translate that condition to
        ``AppError.NOT_FOUND`` so use-cases can react uniformly.

        """
        ...

    async def delete_message(
        self,
        user_id: UserId,
        message_id: str,
    ) -> Result[None, AppError]:
        """Delete a previously sent message from the chat.

        Parameters
        ----------
        ──────────
        user_id:
            Identifies the target chat.
        message_id:
            Platform identifier of the message to remove.

        Returns
        -------
        ───────
        ``Ok(None)``
            Deletion acknowledged by Telegram, or message was already
            absent (idempotent contract).

        ``Err(AppError)``
            - ``AppError.FORBIDDEN``   — bot lacks permission (must be
              admin in group chats; cannot delete others' messages
              older than 48 h).
            - ``AppError.UNAVAILABLE`` — network / timeout failure.
            - ``AppError.INTERNAL``    — unexpected, non-retryable
              failure.

        Notes
        -----
        ─────
        Idempotency: if the message no longer exists the adapter
        SHOULD surface ``Ok(None)`` rather than an error, matching
        the "delete is idempotent" semantic expected by use-cases.
        Adapters that cannot reliably distinguish "already deleted"
        from other errors MAY propagate ``AppError.NOT_FOUND``;
        callers must be prepared for both behaviours.

        """
        ...

    async def send_document(
        self,
        user_id: UserId,
        document_id: str,
        caption: str,
    ) -> Result[str, AppError]:
        """Deliver a document file to *user_id*.

        Parameters
        ----------
        ──────────
        user_id:
            Recipient's domain identity.
        document_id:
            Opaque file reference understood by the adapter.  This may
            be:
            * A Telegram ``file_id`` for previously uploaded files.
            * An absolute filesystem path resolved by the adapter
              before uploading.
            * A pre-signed URL (adapter-dependent).
        caption:
            Short description displayed beneath the document
            (≤ 1 024 chars per Telegram constraints; adapters MUST
            truncate or reject).

        Returns
        -------
        ───────
        ``Ok(str)``
            Platform identifier of the document message.

        ``Err(AppError)``
            - ``AppError.INVALID_INPUT`` — file too large, unsupported
              media type, or *caption* longer than the platform limit
              when the adapter is configured to reject rather than
              truncate.
            - ``AppError.NOT_FOUND``     — *document_id* unresolvable.
            - ``AppError.FORBIDDEN``     — bot blocked / kicked.
            - ``AppError.RATE_LIMITED``  — Telegram throttled the bot.
            - ``AppError.UNAVAILABLE``   — network / timeout failure.
            - ``AppError.INTERNAL``      — unexpected, non-retryable
              failure.

        """
        ...
