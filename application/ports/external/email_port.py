"""EmailPort — outbound port for sending verification emails.

BAYAN AUTH MIGRATION — Phase 2.D
─────────────────────────────────
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class EmailPort(Protocol):
    """Outbound port: send transactional emails."""

    async def send_verification_code(
        self,
        to_email: str,
        code: str,
        *,
        ttl_minutes: int = 10,
    ) -> None:
        """Send a verification code to *to_email*.

        Parameters
        ----------
        to_email:
            The recipient email address.
        code:
            The verification code to send.
        ttl_minutes:
            How many minutes the code is valid for (displayed in the email).
        """
        ...

    async def send_account_restore_notice(
        self,
        to_email: str,
        user_name: str,
    ) -> None:
        """Notify the user that their account was restored after login."""
        ...
