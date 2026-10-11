"""Telegram Login Widget signature verification adapter.

BAYAN AUTH MIGRATION — Phase 5, Batch 5.C
──────────────────────────────────────────
Verifies the HMAC-SHA256 signature of Telegram login widget data
using the bot token as the secret key.

See: https://core.telegram.org/widgets/login#checking-authorization
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import time

from application.ports.external.telegram_signature_port import TelegramAuthData

logger = logging.getLogger(__name__)


class TelegramSignatureAdapter:
    """Verifies Telegram Login Widget authorization data.

    Usage::

        adapter = TelegramSignatureAdapter(bot_token="...")
        data = await adapter.verify(auth_data_dict)
    """

    def __init__(self, bot_token: str) -> None:
        # Telegram uses the SHA-256 hash of the bot token as the HMAC key
        self._secret_key = hashlib.sha256(bot_token.encode()).digest()
        self._max_age_seconds = 300  # 5 minutes (security fix M-004)

    def verify(
        self,
        data: dict[str, str],
        *,
        max_age_seconds: int | None = None,
    ) -> TelegramAuthData | None:
        """Verify the Telegram login widget callback data.

        Parameters
        ----------
        data:
            The callback data from Telegram (typically query parameters).
        max_age_seconds:
            Maximum age of ``auth_date`` in seconds. Defaults to 300 seconds (5 minutes).

        Returns
        -------
        TelegramAuthData or None
            ``None`` when the signature is invalid or the data is too old.
        """
        received_hash = data.get("hash", "")
        if not received_hash:
            return None

        # Build the data-check-string per Telegram spec:
        # Sort all fields alphabetically except "hash",
        # format as "key=value" joined by "\\n"
        items = sorted(
            [f"{k}={v}" for k, v in data.items() if k != "hash"],
        )
        check_string = "\n".join(items)

        # Compute expected HMAC-SHA256
        expected_hash = hmac.new(
            self._secret_key,
            check_string.encode(),
            hashlib.sha256,
        ).hexdigest()

        if not hmac.compare_digest(expected_hash, received_hash):
            logger.warning("[TelegramAuth] Signature mismatch — possible forgery.")
            return None

        # Check auth_date freshness
        auth_date_str = data.get("auth_date", "0")
        try:
            auth_date = int(auth_date_str)
        except (ValueError, TypeError):
            logger.warning("[TelegramAuth] Invalid auth_date: %r", auth_date_str)
            return None

        max_age = max_age_seconds or self._max_age_seconds
        if time.time() - auth_date > max_age:
            logger.warning("[TelegramAuth] auth_date too old (%d).", auth_date)
            return None

        try:
            return TelegramAuthData(
                telegram_id=int(data["id"]),
                first_name=data.get("first_name", ""),
                last_name=data.get("last_name"),
                username=data.get("username"),
                photo_url=data.get("photo_url"),
                auth_date=auth_date,
            )
        except (KeyError, ValueError, TypeError) as exc:
            logger.warning("[TelegramAuth] Malformed data: %s", exc)
            return None
