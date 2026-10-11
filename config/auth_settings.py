"""config/auth_settings.py — Bayan Central Authentication settings.

BAYAN AUTH MIGRATION
────────────────────
Pydantic-v2 settings for the central auth system.
All values are driven by environment variables with sensible defaults.
"""

from __future__ import annotations

import os
from functools import lru_cache

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class AuthSettings(BaseSettings):
    """Authentication & identity settings resolved from environment variables.

    All fields are read-only after construction; call get_auth_settings()
    to obtain the process-wide singleton.
    """

    model_config = SettingsConfigDict(
        # See config/settings.py: BAYAN_ENV_FILE="" keeps pytest hermetic.
        env_file=os.getenv("BAYAN_ENV_FILE", ".env") or None,
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # ── JWT ────────────────────────────────────────────────────
    JWT_SECRET_KEY: str = Field(
        ...,
        description="HMAC secret key for signing JWT tokens (≥ 32 bytes recommended).",
    )
    JWT_ALGORITHM: str = Field(
        default="HS256",
        description="JWT signing algorithm (HS256 or RS256).",
    )
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(
        default=15,
        description="Access token lifetime in minutes.",
    )
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = Field(
        default=30,
        description="Refresh token lifetime in days.",
    )

    # ── Magic Link & Link Tokens ───────────────────────────────
    MAGIC_LINK_EXPIRE_MINUTES: int = Field(
        default=5,
        description="One-time login magic link lifetime in minutes.",
    )
    LINK_TOKEN_EXPIRE_MINUTES: int = Field(
        default=10,
        description="Temporary link-token (deep-link) lifetime in minutes.",
    )

    # ── Account Deletion ───────────────────────────────────────
    ACCOUNT_DELETION_GRACE_DAYS: int = Field(
        default=30,
        description="Grace period (days) before permanent account deletion.",
    )

    # ── Rate Limiting ──────────────────────────────────────────
    AUTH_RATE_LIMIT_ATTEMPTS: int = Field(
        default=5,
        description="Max consecutive failed login attempts before IP is blocked.",
    )
    AUTH_RATE_LIMIT_WINDOW_MINUTES: int = Field(
        default=15,
        description="Minutes to block an IP after exceeding failed attempts.",
    )
    # C-004 / F-7: the register budget was hardcoded as (3, 3600) in
    # presentation/api/auth_rate_limiter.py, which made it impossible for a
    # test suite to create more than three accounts per hour per IP without
    # editing source. Configurable here, with the secure values kept as the
    # defaults so production behaviour is unchanged unless explicitly relaxed.
    AUTH_REGISTER_RATE_LIMIT_ATTEMPTS: int = Field(
        default=3,
        description="Max registrations per window per IP. Raise for test/CI only.",
    )
    AUTH_REGISTER_RATE_LIMIT_WINDOW_MINUTES: int = Field(
        default=60,
        description="Minutes in the registration window.",
    )
    # Same argument as the register budget: a 2FA *suite* legitimately performs
    # more challenge completions from one IP than a human ever would, so the
    # window has to be adjustable to run it. Defaults are unchanged.
    AUTH_2FA_RATE_LIMIT_ATTEMPTS: int = Field(
        default=5,
        description="Max 2FA challenge attempts per window per IP.",
    )
    AUTH_2FA_RATE_LIMIT_WINDOW_MINUTES: int = Field(
        default=15,
        description="Minutes in the 2FA challenge window.",
    )
    # Same argument again, for the refresh budget: it was hardcoded as
    # (60, 900) in presentation/api/auth_rate_limiter.py. The bucket is keyed
    # per client IP, so every Playwright test in a run draws from one budget —
    # a single browser-suite invocation legitimately refreshes more than 60
    # times per 15 minutes. Defaults reproduce the previous hardcoded values
    # exactly, so production behaviour is unchanged unless explicitly relaxed.
    AUTH_REFRESH_RATE_LIMIT_ATTEMPTS: int = Field(
        default=60,
        description="Max token refreshes per window per IP. Raise for test/CI only.",
    )
    AUTH_REFRESH_RATE_LIMIT_WINDOW_MINUTES: int = Field(
        default=15,
        description="Minutes in the token refresh window.",
    )

    # Same argument for the admin console's per-IP read budget. It was
    # hardcoded as (30, 60) in presentation/api/admin_rate_limiter.py, and a
    # single /admin page load issues ~6 admin reads (users, stats, permissions,
    # and each tab's own fetch). Several loads from one operator therefore
    # exhaust the window and the console starts answering 429 on its own
    # endpoints. Defaults reproduce the previous hardcoded values exactly.
    ADMIN_RATE_LIMIT_READ_ATTEMPTS: int = Field(
        default=30,
        description="Max admin read requests per window per IP. Raise for test/CI only.",
    )
    ADMIN_RATE_LIMIT_WRITE_ATTEMPTS: int = Field(
        default=20,
        description="Max admin write requests per window per IP. Raise for test/CI only.",
    )
    ADMIN_RATE_LIMIT_SENSITIVE_ATTEMPTS: int = Field(
        default=5,
        description="Max admin sensitive requests per window per IP.",
    )
    ADMIN_RATE_LIMIT_BACKUP_ATTEMPTS: int = Field(
        default=3,
        description="Max admin backup requests per window per IP.",
    )
    ADMIN_RATE_LIMIT_WINDOW_SECONDS: int = Field(
        default=60,
        description="Seconds in the admin rate-limit window.",
    )

    # ── Telegram ───────────────────────────────────────────────
    # F-17: optional so the API can boot without a Telegram token; the bot
    # entrypoint enforces a present token before starting.
    BOT_TOKEN: str | None = Field(
        default=None,
        description="Telegram Bot API token used for login widget verification (required only for the bot process).",
    )

    # ── Google OAuth ───────────────────────────────────────────
    GOOGLE_OAUTH_CLIENT_ID: str | None = Field(
        default=None,
        description="Google OAuth 2.0 client ID for web login.",
    )
    GOOGLE_OAUTH_CLIENT_SECRET: str | None = Field(
        default=None,
        description="Google OAuth 2.0 client secret.",
    )
    GOOGLE_OAUTH_REDIRECT_URI: str | None = Field(
        default=None,
        description="Google OAuth redirect URI (e.g. https://api.bayan.app/auth/google/callback).",
    )

    # ── Password Hashing ───────────────────────────────────────
    HASHER_ALGORITHM: str = Field(
        default="argon2",
        description="Password/token hashing algorithm (argon2 or bcrypt).",
    )

    # ── Environment ───────────────────────────────────────────
    ENVIRONMENT: str = Field(
        default="development",
        description=(
            'Runtime environment: "development" or "production".  Used to '
            "enable production-only requirements (e.g. a real TOTP key)."
        ),
    )

    # ── TOTP Encryption ───────────────────────────────────────
    TOTP_ENCRYPTION_KEY: str = Field(
        default="",
        description="AES-256-GCM key for encrypting TOTP secrets at rest (32 bytes hex-encoded). "
        "If empty, falls back to base64 encoding (insecure, for migration only).",
    )

    @model_validator(mode="after")
    def totp_encryption_key_valid(self) -> AuthSettings:
        """Validate ``TOTP_ENCRYPTION_KEY`` shape and production requirement.

        Reading ``ENVIRONMENT`` as a declared field (instead of the previous
        ``os.environ`` peek from a ``field_validator``) means the production
        check also honours values supplied via ``.env`` / ``BAYAN_ENV_FILE``,
        not just the raw process environment.

        An invalid key is rejected loudly rather than silently downgraded:
        ``TotpEncryptor`` used to fall back to plain base64 when the key was
        not valid hex, which would store TOTP secrets unprotected while the
        operator believed AES-256-GCM was in effect.
        """
        key = self.TOTP_ENCRYPTION_KEY.strip()
        if not key:
            if self.ENVIRONMENT.lower() == "production":
                raise ValueError(
                    "TOTP_ENCRYPTION_KEY must be set in production. "
                    "Without it, TOTP secrets are stored with only base64 encoding (insecure)."
                )
            return self
        try:
            raw = bytes.fromhex(key)
        except ValueError as exc:
            raise ValueError(
                "TOTP_ENCRYPTION_KEY must be 64 hexadecimal characters (32 bytes). "
                'Generate one with: python -c "import secrets; print(secrets.token_hex(32))"'
            ) from exc
        if len(raw) != 32:
            raise ValueError(
                f"TOTP_ENCRYPTION_KEY must decode to exactly 32 bytes, got {len(raw)}. "
                'Generate one with: python -c "import secrets; print(secrets.token_hex(32))"'
            )
        return self

    # ── Email ──────────────────────────────────────────────────
    SMTP_HOST: str | None = Field(
        default=None,
        description="SMTP server host for verification emails.",
    )
    SMTP_PORT: int = Field(
        default=587,
        description="SMTP server port.",
    )
    SMTP_USER: str | None = Field(
        default=None,
        description="SMTP username.",
    )
    SMTP_PASSWORD: str | None = Field(
        default=None,
        description="SMTP password.",
    )
    SMTP_FROM_EMAIL: str | None = Field(
        default=None,
        description="Sender email address for verification emails.",
    )
    SMTP_TLS_MODE: str = Field(
        default="auto",
        description=(
            "SMTP transport security: 'auto' (implicit SSL on port 465, else "
            "STARTTLS), 'starttls' (:587), 'ssl' (:465), or 'none' (plain, "
            "insecure — dev only)."
        ),
    )
    VERIFICATION_CODE_EXPIRE_MINUTES: int = Field(
        default=10,
        description="Email verification code lifetime in minutes.",
    )

    # ── Validators ─────────────────────────────────────────────

    @field_validator("JWT_SECRET_KEY")
    @classmethod
    def jwt_secret_key_strength(cls, v: str) -> str:
        if len(v.encode()) < 32:
            raise ValueError("JWT_SECRET_KEY should be at least 32 bytes for adequate HMAC security.")
        return v

    @field_validator("BOT_TOKEN")
    @classmethod
    def bot_token_not_empty(cls, v: str | None) -> str | None:
        """Strip; an empty value resolves to None so API-only boot works (F-17)."""
        if v is None:
            return None
        v = v.strip()
        if not v:
            return None
        return v

    @field_validator("JWT_ALGORITHM")
    @classmethod
    def jwt_algorithm_supported(cls, v: str) -> str:
        allowed = {"HS256", "HS384", "HS512", "RS256"}
        if v not in allowed:
            raise ValueError(f"JWT_ALGORITHM must be one of {allowed}, got {v!r}")
        return v


@lru_cache(maxsize=1)
def get_auth_settings() -> AuthSettings:
    """Return the process-wide AuthSettings singleton.

    The result is cached after the first call so that .env is parsed only
    once.  Call ``get_auth_settings.cache_clear()`` in tests to reload.
    """
    return AuthSettings()  # type: ignore[call-arg]
