"""shared/sentry.py — Sentry SDK initialisation for Bayan backend.

Provides ``init_sentry`` / ``sentry_shutdown`` so every entrypoint
(API, worker, bot) can enable error tracking with a single call.
When the ``sentry_sdk`` package or ``SENTRY_DSN`` is absent the
functions degrade gracefully to no-ops.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any, cast

logger = logging.getLogger(__name__)

try:
    import sentry_sdk
    from sentry_sdk.integrations.fastapi import FastApiIntegration
    from sentry_sdk.integrations.httpx import HttpxIntegration
    from sentry_sdk.integrations.logging import LoggingIntegration
    from sentry_sdk.integrations.redis import RedisIntegration
    from sentry_sdk.integrations.sqlalchemy import SqlalchemyIntegration

    _HAS_SENTRY = True
except ImportError:
    _HAS_SENTRY = False

# Keys stripped from event.user / event.request.data / event.contexts when
# PII scrubbing is enabled (F-16).  Authentication material is removed even
# though the SDK does not attach it by default — belt and braces.
_PII_SENSITIVE_KEYS: frozenset[str] = frozenset(
    {
        "email",
        "username",
        "name",
        "phone",
        "phone_number",
        "ip_address",
        "password",
        "password_hash",
        "hashed_password",
        "token",
        "access_token",
        "refresh_token",
        "authorization",
        "api_key",
        "x-api-key",
        "secret",
        "client_secret",
        "secret_key",
        "encryption_key",
        "private_key",
        "totp",
        "totp_secret",
        "recovery_code",
        "recovery_codes",
        "cookie",
        "set-cookie",
    }
)


def _scrub_dict(mapping: dict) -> dict:
    """Recursively replace values whose keys look sensitive with ``"[FILTERED]"``."""
    for key, value in list(mapping.items()):
        if isinstance(key, str) and key.lower() in _PII_SENSITIVE_KEYS:
            mapping[key] = "[FILTERED]"
        elif isinstance(value, dict):
            mapping[key] = _scrub_dict(value)
    return mapping


def _make_before_send(scrub_pii: bool) -> Callable[[dict, dict], dict] | None:
    """Return a ``before_send`` hook that scrubs PII when enabled."""

    def _before_send(event: dict, hint: dict) -> dict:
        user = event.get("user")
        if isinstance(user, dict):
            event["user"] = _scrub_dict(dict(user))
        request = event.get("request")
        if isinstance(request, dict):
            data = request.get("data")
            if isinstance(data, dict):
                request["data"] = _scrub_dict(dict(data))
            headers = request.get("headers")
            if isinstance(headers, dict):
                request["headers"] = _scrub_dict(dict(headers))
        contexts = event.get("contexts")
        if isinstance(contexts, dict):
            event["contexts"] = _scrub_dict(dict(contexts))
        return event

    return _before_send if scrub_pii else None


def init_sentry(
    dsn: str | None = None,
    *,
    service_name: str = "bayan-api",
    environment: str | None = None,
    traces_sample_rate: float = 0.1,
    scrub_pii: bool = True,
) -> None:
    """Initialise the Sentry SDK.

    Parameters
    ----------
    dsn:
        Sentry DSN.  When *None* or empty, the init is skipped so the
        system works without Sentry in development.
    service_name:
        Value for the ``service`` tag in Sentry events, making per-service
        events filterable in the Sentry UI.
    environment:
        Environment name (e.g. "production", "staging").  Falls back to
        the ``SENTRY_ENVIRONMENT`` env var, then to ``"development"``.
    traces_sample_rate:
        Performance-tracing sampling rate (0.0–1.0).  Default 0.1 to
        keep costs reasonable in production.
    scrub_pii:
        When ``True`` (default) a ``before_send`` hook strips known PII
        keys (email, username, passwords, tokens, phone numbers) from
        events before they leave the process.
    """
    import os

    effective_dsn = dsn or os.environ.get("SENTRY_DSN", "")
    env = environment or os.environ.get("SENTRY_ENVIRONMENT", "")

    # Fall back to the central Settings singleton.  The worker and bot
    # entrypoints call ``init_sentry()`` without a DSN and never load ``.env``,
    # so a DSN configured only in ``.env`` used to leave those services
    # untracked while the API — which passes ``settings.SENTRY_DSN``
    # explicitly — reported errors normally.  ``get_settings`` is imported
    # lazily to avoid a config<->shared import cycle and guarded because it
    # requires other env (e.g. DATABASE_URL) that may be absent in tests.
    if not effective_dsn or not env:
        try:
            from config.settings import get_settings

            _settings = get_settings()
            effective_dsn = effective_dsn or (_settings.SENTRY_DSN or "")
            env = env or (_settings.SENTRY_ENVIRONMENT or "")
        except Exception as exc:
            logger.debug("[Sentry] Settings fallback unavailable (%s) — using env only.", exc)

    if not effective_dsn:
        logger.info("[Sentry] SENTRY_DSN not set — error tracking disabled.")
        return

    if not _HAS_SENTRY:
        logger.warning("[Sentry] sentry-sdk not installed — error tracking disabled.")
        return

    env = env or "development"

    sentry_sdk.init(
        dsn=effective_dsn,
        environment=env,
        traces_sample_rate=traces_sample_rate,
        integrations=[
            FastApiIntegration(),
            HttpxIntegration(),
            LoggingIntegration(level=None, event_level=logging.ERROR),
            RedisIntegration(),
            SqlalchemyIntegration(),
        ],
        send_default_pii=not scrub_pii,
        before_send=cast(Any, _make_before_send(scrub_pii)),
    )
    if _HAS_SENTRY:
        sentry_sdk.set_tag("service", service_name)
    logger.info(
        "[Sentry] Initialised: service=%s environment=%s sample_rate=%.2f scrub_pii=%s",
        service_name,
        env,
        traces_sample_rate,
        scrub_pii,
    )


def sentry_shutdown() -> None:
    """Flush pending events and shut down the Sentry SDK."""
    if not _HAS_SENTRY:
        return
    sentry_sdk.flush()
