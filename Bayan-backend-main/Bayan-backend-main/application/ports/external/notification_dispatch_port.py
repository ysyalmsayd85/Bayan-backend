"""Outbound Port — Notification Dispatch Gateway.

application/ports/external/notification_dispatch_port.py
──────────────────────────────────────────────────────────────────────────────

Defines the *pure interface* that any notification-dispatch adapter must
satisfy.  Implementations live in ``infrastructure/adapters/`` and decide HOW
resolved ``NotificationIntent`` objects are handed onward for delivery.

BAYAN MIGRATION — why this port exists
──────────────────────────────────────
``NotifyUsersUseCase`` *resolves* the fan-out (who should be told a book is now
available, and how to reach the file) but deliberately performs NO delivery.
``HarvestBookUseCase`` previously read only the resolved *count* and discarded
the intents themselves, so nothing downstream ever delivered (audit finding
C-1).  This port is the seam that closes that gap.

Telegram-free contract
──────────────────────
This port says nothing about Telegram, web push, or e-mail.  The harvester
runs on the no-Telegram ``FakeBot`` container, so the adapter wired into it
MUST be a non-presentation implementation — e.g. an *outbox writer* that
persists the intents to durable storage.  A separate presentation-side
consumer (the Telegram bot container, the API push service, …) then drains
that store and performs the actual delivery.  Keeping dispatch behind this
interface is what lets the daemon stay free of any delivery gateway.

Design note
───────────
``NotificationIntent`` is the presentation-agnostic carrier DTO defined
alongside ``NotifyUsersUseCase``.  It is imported here for precise typing; a
future cleanup may relocate it under ``application/dto`` so this port has no
import edge into the use-case module.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from application.use_cases.notify_user_use_case import NotificationIntent
from shared.errors import AppError
from shared.result import Result

__all__ = ["NotificationDispatchPort"]


@runtime_checkable
class NotificationDispatchPort(Protocol):
    """Outbound port for handing resolved notification intents onward.

    Implementations
    ───────────────
    ``infrastructure.adapters.outbox_notification_dispatcher.OutboxNotificationDispatcher``
        Telegram-free: persists each intent to the ``notification_outbox``
        table.  Safe to run inside the harvester daemon.

    A future presentation-side consumer drains the outbox and performs the
    actual delivery (Telegram ``send_document`` via ``file_url``, etc.),
    marking each ``BookRequest`` FULFILLED on success.
    """

    async def dispatch(
        self,
        intents: list[NotificationIntent],
    ) -> Result[int, AppError]:
        """Hand *intents* onward for delivery.

        Parameters
        ----------
        ──────────
        intents:
            The list of ``NotificationIntent`` resolved by
            ``NotifyUsersUseCase``.  May be empty — implementations MUST treat
            an empty list as a successful no-op and return ``Ok(0)``.

        Returns
        -------
        ───────
        ``Ok(int)``
            The number of intents accepted for delivery (e.g. rows written to
            the outbox).  Implementations that de-duplicate MAY return a value
            smaller than ``len(intents)``.

        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage / transport failure.
            - ``AppError.INTERNAL``    — unexpected, non-retryable failure.

        Contract
        ────────
        This method MUST NOT raise.  Every failure is surfaced as ``Err`` so the
        harvest pipeline can log-and-continue without aborting a successful
        harvest over a downstream delivery hiccup.

        """
        ...
