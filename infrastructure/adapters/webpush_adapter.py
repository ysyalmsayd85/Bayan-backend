"""Web Push sender adapter backed by ``pywebpush``.

infrastructure/adapters/webpush_adapter.py
───────────────────────────────────────────
Implements the ``PushSender`` port (F5).  Delivers an encrypted push message
to every Web Push subscription owned by the target reader:

  • VAPID credentials come from env (`VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`,
    `VAPID_SUBJECT`).  When unset the sender is a no-op (returns 0) so the app
    boots without push configuration.
  • Stale subscriptions (410 Gone / 404 Not Found from the push service) are
    pruned from the registry automatically.
  • Delivery runs in a thread executor so it never blocks the event loop.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import TYPE_CHECKING

from application.ports.external.push_sender_port import PushSender
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

if TYPE_CHECKING:
    from application.ports.repositories.push_subscription_repo import PushSubscriptionRepo

logger = logging.getLogger(__name__)

try:  # pragma: no cover - optional dependency
    from pywebpush import WebPushException, webpush
except ImportError:  # pragma: no cover - graceful degradation without pywebpush
    WebPushException = Exception
    webpush = None

_STALE_STATUS = {404, 410}


class WebPushSender(PushSender):
    def __init__(
        self,
        subscription_repo: PushSubscriptionRepo,
        vapid_private_key: str | None,
        vapid_public_key: str | None,
        vapid_subject: str | None,
    ) -> None:
        self._subscription_repo = subscription_repo
        self._vapid_private_key = vapid_private_key
        self._vapid_public_key = vapid_public_key
        self._vapid_subject = vapid_subject

    @property
    def _configured(self) -> bool:
        return bool(webpush is not None and self._vapid_private_key and self._vapid_subject)

    async def send(
        self,
        user_id: UserId,
        title: str,
        body: str,
        payload: dict | None = None,
        url: str | None = None,
    ) -> Result[int, AppError]:
        if not self._configured:
            logger.info("[WebPushSender] VAPID not configured; skipping push for user=%s.", user_id)
            return Ok(0)

        subscriptions = await self._subscription_repo.list_for_user(user_id)
        if subscriptions.is_err():
            return Err(subscriptions.unwrap_err())
        subs = subscriptions.unwrap()
        if not subs:
            return Ok(0)

        message = json.dumps(
            {
                "title": title,
                "body": body,
                "payload": payload or {},
                "url": url,
            }
        )

        sent = 0
        for subscription in subs:
            try:
                await asyncio.to_thread(
                    self._deliver,
                    subscription.endpoint,
                    subscription.p256dh,
                    subscription.auth,
                    message,
                )
                sent += 1
            except Exception as exc:
                status = getattr(getattr(exc, "response", None), "status_code", None)
                if isinstance(exc, WebPushException) and status in _STALE_STATUS:
                    logger.info(
                        "[WebPushSender] pruning stale subscription endpoint=%s (status=%s).",
                        subscription.endpoint,
                        status,
                    )
                    await self._subscription_repo.remove_by_endpoint(subscription.endpoint)
                else:
                    logger.warning(
                        "[WebPushSender] push failed for user=%s endpoint=%s: %s",
                        user_id,
                        subscription.endpoint,
                        exc,
                    )

        logger.info("[WebPushSender] delivered %d/%d push(es) for user=%s.", sent, len(subs), user_id)
        return Ok(sent)

    def _deliver(self, endpoint: str, p256dh: str, auth: str, message: str) -> None:
        """Synchronous pywebpush call (runs in a thread)."""
        if webpush is None:  # pragma: no cover - defensive
            raise RuntimeError("pywebpush is not installed")
        webpush(
            subscription_info={
                "endpoint": endpoint,
                "keys": {"p256dh": p256dh, "auth": auth},
            },
            data=message,
            vapid_private_key=self._vapid_private_key,
            vapid_claims={"sub": self._vapid_subject} if self._vapid_subject else {},
        )
