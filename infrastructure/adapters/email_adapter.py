"""SMTP-based email adapter for sending verification codes.

BAYAN AUTH MIGRATION — Phase 5, Batch 5.C
──────────────────────────────────────────
Implements ``EmailPort`` using stdlib ``smtplib`` with a 10-second timeout
and runs the blocking SMTP call in a thread pool so the event loop is never
blocked when the SMTP server is unreachable or slow.

PHASE 4 (P4-4)
──────────────
* Configurable TLS mode (``starttls`` default / ``ssl`` / ``none``) so both
  ``:587`` (STARTTLS) and ``:465`` (implicit TLS) providers are supported.
* Mail-send metrics (:code:`bayan_email_sent_total`) are recorded per result.
* Fail-closed: when ``dev_mode`` is off but SMTP is not configured, sending
  raises instead of silently attempting ``localhost``.
"""

from __future__ import annotations

import asyncio
import logging
import ssl
from email.mime.text import MIMEText

from application.ports.external.email_port import EmailPort

logger = logging.getLogger(__name__)

from typing import Any

_SMTP_TIMEOUT = 10

EMAIL_SENT_TOTAL: Any

try:
    from prometheus_client import Counter

    EMAIL_SENT_TOTAL = Counter(
        "bayan_email_sent_total",
        "Outbound emails by result",
        labelnames=["result"],
    )
except Exception:  # pragma: no cover - metrics are best-effort

    class _NoopCounter:
        def labels(self, **_labels: str) -> _NoopCounter:
            return self

        def inc(self, amount: int = 1) -> None: ...

    EMAIL_SENT_TOTAL = _NoopCounter()

_TLS_MODES = {"starttls", "ssl", "none"}
_PROD_SEND_FAILURE_MSG = (
    "SMTP is not configured but dev_mode=False — refusing to send. "
    "Set SMTP_HOST/SMTP_USER/SMTP_PASSWORD or run in dev mode."
)


def _resolve_tls_mode(requested: str, port: int) -> str:
    """Pick the effective TLS mode.

    ``auto`` infers implicit TLS (ssl) on port 465, otherwise STARTTLS.
    """
    mode = (requested or "auto").strip().lower()
    if mode == "auto":
        return "ssl" if port == 465 else "starttls"
    if mode in _TLS_MODES:
        return mode
    raise ValueError(f"Invalid SMTP TLS mode {requested!r}: must be one of auto/starttls/ssl/none.")


class SmtpEmailAdapter(EmailPort):
    """SMTP-based implementation of ``EmailPort``.

    In development mode (``dev_mode=True``), emails are logged instead of sent.
    The blocking ``smtplib`` call is offloaded via ``asyncio.to_thread``.
    """

    def __init__(
        self,
        *,
        smtp_host: str | None = None,
        smtp_port: int = 587,
        smtp_user: str | None = None,
        smtp_password: str | None = None,
        from_email: str | None = None,
        dev_mode: bool = True,
        tls_mode: str = "auto",
    ) -> None:
        self._smtp_host = smtp_host
        self._smtp_port = smtp_port
        self._smtp_user = smtp_user
        self._smtp_password = smtp_password
        self._from_email = from_email or "noreply@bayan.app"
        self._dev_mode = dev_mode
        self._tls_mode = _resolve_tls_mode(tls_mode, self._smtp_port)

    async def send_verification_code(
        self,
        to_email: str,
        code: str,
        *,
        ttl_minutes: int = 10,
    ) -> None:
        subject = "بريدك التحقق من حساب بيان"
        body = (
            f"مرحباً،\n\n"
            f"رمز التحقق الخاص بك هو: {code}\n"
            f"هذا الرمز صالح لمدة {ttl_minutes} دقائق.\n\n"
            f"شكراً لاستخدامك مكتبة زمزم.\n"
        )
        await self._send(to_email, subject, body)

    async def send_account_restore_notice(
        self,
        to_email: str,
        user_name: str,
    ) -> None:
        subject = "تمت استعادة حسابك في بيان"
        body = (
            f"مرحباً {user_name},\n\n"
            f"تمت استعادة حسابك في بيان بنجاح."
            f"إذا لم تقم بهذا الإجراء، يرجى الاتصال بالدعم.\n\n"
            f"شكراً لاستخدامك مكتبة زمزم.\n"
        )
        await self._send(to_email, subject, body)

    async def _send(self, to_email: str, subject: str, body: str) -> None:
        """Internal send method — logs in dev mode, SMTP in production."""
        if self._dev_mode:
            logger.info(
                "[EmailAdapter] DEV MODE — To: %s | Subject: %s | Body: %s",
                to_email,
                subject,
                body,
            )
            EMAIL_SENT_TOTAL.labels(result="dev").inc()
            return

        # Fail-closed: never try to connect to an implicit localhost SMTP when
        # the operator has not configured one.
        if not (self._smtp_host and self._smtp_user):
            logger.error("[EmailAdapter] %s", _PROD_SEND_FAILURE_MSG)
            EMAIL_SENT_TOTAL.labels(result="not_configured").inc()
            raise RuntimeError(_PROD_SEND_FAILURE_MSG)

        msg = MIMEText(body, "plain", "utf-8")
        msg["Subject"] = subject
        msg["From"] = self._from_email
        msg["To"] = to_email

        try:
            import smtplib

            def _do_send() -> None:
                # Implicit TLS (e.g. port 465) uses SMTP_SSL; STARTTLS (587)
                # and plain (none) use SMTP + starttls()/plain text.
                # F-08: verify the peer's certificate instead of trusting any
                # server (STARTTLS with no context skips hostname + chain
                # validation → MITMable).
                context = ssl.create_default_context()
                if self._tls_mode == "ssl":
                    with smtplib.SMTP_SSL(
                        self._smtp_host or "localhost",
                        self._smtp_port,
                        timeout=_SMTP_TIMEOUT,
                        context=context,
                    ) as server:
                        if self._smtp_user and self._smtp_password:
                            server.login(self._smtp_user, self._smtp_password)
                        server.send_message(msg)
                    return

                with smtplib.SMTP(
                    self._smtp_host or "localhost",
                    self._smtp_port,
                    timeout=_SMTP_TIMEOUT,
                ) as server:
                    if self._tls_mode == "starttls":
                        server.starttls(context=context)
                    if self._smtp_user and self._smtp_password:
                        server.login(self._smtp_user, self._smtp_password)
                    server.send_message(msg)

            await asyncio.to_thread(_do_send)
            logger.info("[EmailAdapter] Sent to %s — %s", to_email, subject)
            EMAIL_SENT_TOTAL.labels(result="sent").inc()
        except OSError as exc:
            logger.error("[EmailAdapter] Failed to send to %s: %s", to_email, exc)
            EMAIL_SENT_TOTAL.labels(result="error").inc()
            raise
