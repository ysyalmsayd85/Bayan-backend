"""Pydantic v2 request/response schemas for authentication.

BAYAN AUTH MIGRATION — Phase 9, Batch 9.A
──────────────────────────────────────────
"""

from __future__ import annotations

from pydantic import BaseModel, EmailStr, Field

# ── Request Bodies ──────────────────────────────────────────────────────────


class LoginTelegramIn(BaseModel):
    """Request body for POST /auth/telegram."""

    auth_data: dict[str, str] = Field(
        description="Telegram Login Widget callback data (id, first_name, hash, …).",
    )
    ip_address: str | None = None


class LoginGoogleIn(BaseModel):
    """Request body for POST /auth/google."""

    id_token: str = Field(description="Google-signed ID token from the client.")
    ip_address: str | None = None


class RefreshTokenIn(BaseModel):
    """Request body for POST /auth/refresh.

    ``refresh_token`` is optional: in httpOnly-cookie mode the client posts an
    empty body and the token is read from the ``bayan_refresh`` cookie instead
    (V-001 / stage 5.6).
    """

    refresh_token: str | None = Field(
        default=None,
        description="The raw refresh token. May be omitted when using the httpOnly cookie.",
    )


class LogoutIn(BaseModel):
    """Request body for POST /auth/logout.

    ``refresh_token`` may be omitted in httpOnly-cookie mode — the cookie is
    revoked via the ``bayan_refresh`` httpOnly cookie attached to the request
    (V-001 / 5.6) and cleared by the server.
    """

    refresh_token: str | None = Field(
        default=None,
        description="The raw refresh token to revoke. May be omitted in cookie mode.",
    )


# ── Response Bodies ─────────────────────────────────────────────────────────


class TokenOut(BaseModel):
    """Successful authentication/refresh response."""

    access_token: str
    refresh_token: str | None = None
    token_type: str = "bearer"
    user_id: str
    expires_in: int
    tenant_id: str
    is_new_user: bool = False


class LogoutOut(BaseModel):
    """Logout response."""

    was_revoked: bool


# ── Registration & Email Verification (S5) ──────────────────────────────────


class LoginPasswordIn(BaseModel):
    """Request body for POST /auth/login."""

    email: EmailStr
    password: str


class RegisterIn(BaseModel):
    """Request body for POST /auth/register.

    Accepts both ``name`` and ``display_name`` for the display name, so
    clients sending either field populate the account name correctly.
    """

    model_config = {"populate_by_name": True}

    email: EmailStr
    password: str = Field(min_length=8, description="Password (min 8 chars).")
    name: str = Field(default="", validation_alias="display_name")
    tenant_name: str = ""
    language: str = "ar"


class RegisterOut(BaseModel):
    """Registration response."""

    user_id: str
    tenant_id: str
    message: str
    email_verified: bool = False


class VerifyEmailIn(BaseModel):
    """Request body for POST /auth/verify-email."""

    email: EmailStr
    code: str


class VerifyEmailOut(BaseModel):
    """Email verification response."""

    verified: bool
    user_id: str


class ResendVerificationIn(BaseModel):
    """Request body for POST /auth/resend-verification."""

    email: EmailStr


class ResendVerificationOut(BaseModel):
    """Resend verification response."""

    message: str


class LinkEmailIn(BaseModel):
    """Request body for POST /auth/link-email."""

    email: EmailStr = Field(description="Email address to link to the account.")
    password: str = Field(min_length=8, description="Password for email-based login.")


class LinkEmailOut(BaseModel):
    """Link-email response."""

    user_id: str
    message: str


class ExportDataOut(BaseModel):
    """User data export response (GDPR data portability)."""

    user_id: str
    email: str
    display_name: str
    language: str
    created_at: str
    tenant_id: str | None = None
    sessions: list[dict[str, object]] = []
    roles: list[dict[str, object]] = []
    requests: list[dict[str, object]] = []
    audit_events: list[dict[str, object]] = []


# ── Password Reset (Phase 3.1) ──────────────────────────────────────────────


class ForgotPasswordIn(BaseModel):
    """Request body for POST /auth/forgot-password."""

    email: EmailStr


class ForgotPasswordOut(BaseModel):
    """Forgot password response (always 200 — no user enumeration)."""

    message: str


class ResetPasswordIn(BaseModel):
    """Request body for POST /auth/reset-password."""

    token: str = Field(description="The reset token from the email.")
    new_password: str = Field(min_length=8, description="New password (min 8 chars).")


class ResetPasswordOut(BaseModel):
    """Reset password response."""

    message: str


# ── 2FA Auth Challenge (Phase 3.3) ──────────────────────────────────────────


class Auth2faIn(BaseModel):
    """Request body for POST /auth/2fa."""

    challenge_token: str = Field(description="Short-lived challenge token from login.")
    code: str = Field(description="TOTP code or recovery code.")


class Auth2faOut(BaseModel):
    """2FA authentication response — full session tokens."""

    access_token: str
    refresh_token: str | None = None
    token_type: str = "bearer"
    user_id: str
    expires_in: int
    tenant_id: str


# ── Email OTP 2FA (F6.1) ────────────────────────────────────────────────────


class SendOtpIn(BaseModel):
    """Request body for POST /auth/otp/send."""

    challenge_token: str = Field(description="Short-lived challenge token from login.")


class SendOtpOut(BaseModel):
    """OTP send response."""

    message: str
    expires_in: int


class VerifyOtpIn(BaseModel):
    """Request body for POST /auth/otp/verify."""

    challenge_token: str = Field(description="Short-lived challenge token from login.")
    code: str = Field(description="6-digit OTP code sent to email.")


class VerifyOtpOut(BaseModel):
    """OTP verification response — full session tokens."""

    access_token: str
    refresh_token: str | None = None
    token_type: str = "bearer"
    user_id: str
    expires_in: int
    tenant_id: str
