"""HTTP router for authentication endpoints.

BAYAN AUTH MIGRATION — Phase 9, Batch 9.C
──────────────────────────────────────────
POST /auth/telegram  — login via Telegram Login Widget
POST /auth/google    — login via Google OAuth 2.0
POST /auth/refresh   — refresh an access token
POST /auth/logout    — revoke a session
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, Request, Response

from application.ports.external.jwt_port import JwtPort
from application.ports.repositories.audit_repo import AuditRepo
from application.ports.repositories.session_repo import SessionRepo
from application.ports.repositories.user_repo import UserRepo
from application.use_cases.auth.confirm_email_uc import (
    ConfirmEmailInput,
    ConfirmEmailUseCase,
)
from application.use_cases.auth.forgot_password_use_case import (
    ForgotPasswordInput,
    ForgotPasswordUseCase,
)
from application.use_cases.auth.link_email_uc import (
    LinkEmailInput,
    LinkEmailUseCase,
)
from application.use_cases.auth.login_with_google_use_case import (
    LoginWithGoogleInput,
    LoginWithGoogleUseCase,
)
from application.use_cases.auth.login_with_password_use_case import (
    LoginWithPasswordInput,
    LoginWithPasswordUseCase,
)
from application.use_cases.auth.login_with_telegram_use_case import (
    LoginWithTelegramInput,
    LoginWithTelegramUseCase,
)
from application.use_cases.auth.logout_use_case import (
    LogoutInput,
    LogoutUseCase,
)
from application.use_cases.auth.refresh_session_use_case import (
    RefreshSessionInput,
    RefreshSessionUseCase,
)
from application.use_cases.auth.register_user_uc import (
    RegisterUserInput,
    RegisterUserUseCase,
)
from application.use_cases.auth.reset_password_use_case import (
    ResetPasswordInput,
    ResetPasswordUseCase,
)
from application.use_cases.auth.send_otp_login_uc import SendOtpLoginInput, SendOtpLoginUseCase
from application.use_cases.auth.send_verification_email_uc import (
    SendVerificationEmailInput,
    SendVerificationEmailUseCase,
)
from application.use_cases.auth.verify_2fa_login_use_case import Verify2faLoginInput, Verify2faLoginUseCase
from application.use_cases.auth.verify_otp_login_uc import VerifyOtpLoginInput, VerifyOtpLoginUseCase
from presentation.api.auth_deps import get_current_user
from presentation.api.auth_rate_limiter import check_auth_rate_limit, refresh_session_subject
from presentation.api.auth_schema import (
    Auth2faIn,
    Auth2faOut,
    ExportDataOut,
    ForgotPasswordIn,
    ForgotPasswordOut,
    LinkEmailIn,
    LinkEmailOut,
    LoginGoogleIn,
    LoginPasswordIn,
    LoginTelegramIn,
    LogoutIn,
    LogoutOut,
    RefreshTokenIn,
    RegisterIn,
    RegisterOut,
    ResendVerificationIn,
    ResendVerificationOut,
    ResetPasswordIn,
    ResetPasswordOut,
    SendOtpIn,
    SendOtpOut,
    TokenOut,
    VerifyEmailIn,
    VerifyEmailOut,
    VerifyOtpIn,
    VerifyOtpOut,
)
from presentation.api.dependencies import (
    get_confirm_email_use_case,
    get_container,
    get_forgot_password_use_case,
    get_jwt_port,
    get_link_email_use_case,
    get_login_with_google_use_case,
    get_login_with_password_use_case,
    get_login_with_telegram_use_case,
    get_logout_use_case,
    get_refresh_session_use_case,
    get_register_user_use_case,
    get_resend_verification_use_case,
    get_reset_password_use_case,
    get_send_otp_login_use_case,
    get_verify_2fa_login_use_case,
    get_verify_otp_login_use_case,
    http_error,
    resolve_dep,
)
from presentation.api.middleware.metrics_middleware import (
    AUTH_REFRESH_REUSE_DETECTED_TOTAL,
    AUTH_REFRESH_TOTAL,
)
from shared.errors import AppError, TokenExpiredError, TokenInvalidError
from shared.ids import UserId, mk_user_id
from shared.time_utils import utc_now

logger = logging.getLogger("bayan.api.auth")

router = APIRouter(prefix="/auth", tags=["auth"])


def _device_fingerprint(request: Request) -> str:
    """Stable fingerprint of the client UA for challenge-token binding (F-001)."""
    import hashlib

    return hashlib.sha256(request.headers.get("user-agent", "").encode("utf-8")).hexdigest()[:16]


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


def _auth_cookie_settings() -> tuple[bool, str]:
    from config.settings import get_settings

    settings = get_settings()
    secure = bool(settings.COOKIE_SECURE)
    samesite = settings.AUTH_COOKIE_SAMESITE
    if samesite == "none" and not secure:
        raise http_error(AppError.INTERNAL, detail="Invalid auth cookie configuration.")
    return secure, samesite


def _set_auth_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    """Set the httpOnly refresh-token cookie.

    Only the refresh token is delivered as a server-set httpOnly cookie
    (V-001 / 5.6). The access token travels in the response body and lives
    in memory on the frontend (C-008) plus the ``Authorization`` header on
    every API call, so it never needs a cookie of its own.

    R7: no ``bayan_session`` HTTP cookie is set here anymore. The previous
    httpOnly access-token cookie collided with the frontend's JS ``=1``
    marker of the same name (the JS write silently taking over once the
    httpOnly cookie expired), leaving the middleware with a stale
    "authenticated" signal. The frontend now derives auth state from the
    in-memory bearer token and the middleware gates on the long-lived
    ``bayan_refresh`` cookie (Path=/, 30 days) instead.

    Cookie security is settings-driven to support cross-site deployments
    (SameSite=None + Secure) while preserving local-dev compatibility.
    """
    secure, samesite = _auth_cookie_settings()
    response.set_cookie(
        key="bayan_refresh",
        value=refresh_token,
        max_age=30 * 86400,  # 30 days
        httponly=True,
        samesite=samesite,
        secure=secure,
        path="/",
    )


def _refresh_token_for_body(refresh_token: str) -> str | None:
    """Return refresh token for JSON body only when explicitly enabled.

    Default (cookie mode): omit from JSON to prevent JS-readable token leakage.
    """
    from config.settings import get_settings

    if get_settings().AUTH_EXPOSE_REFRESH_TOKEN_IN_BODY:
        return refresh_token
    return None


def _clear_auth_cookies(response: Response) -> None:
    secure, samesite = _auth_cookie_settings()
    # Clear legacy and current cookie scopes/attributes.
    response.delete_cookie("bayan_session", path="/")
    response.delete_cookie("bayan_refresh", path="/", httponly=True, samesite=samesite, secure=secure)
    response.delete_cookie("bayan_refresh", path="/auth/refresh", httponly=True, samesite=samesite, secure=secure)


def _enforce_trusted_origin_for_cookie_auth(request: Request) -> None:
    """Reject cookie-authenticated auth requests from untrusted origins (CSRF)."""
    if request.cookies.get("bayan_refresh") is None:
        return
    origin = (request.headers.get("origin") or "").strip().rstrip("/")
    if not origin:
        raise http_error(AppError.FORBIDDEN, detail="Origin is required.")
    from config.settings import get_settings

    allowed = {o.strip().rstrip("/") for o in get_settings().cors_origins if o and o != "*"}
    if origin not in allowed:
        raise http_error(AppError.FORBIDDEN, detail="Untrusted origin.")


@router.post("/telegram", response_model=TokenOut, response_model_exclude_none=True)
async def login_telegram(
    body: LoginTelegramIn,
    request: Request,
    response: Response,
    login_uc: LoginWithTelegramUseCase = Depends(get_login_with_telegram_use_case),
) -> TokenOut:
    """Authenticate via Telegram Login Widget."""
    await check_auth_rate_limit(request, "telegram-login")
    result = await login_uc(
        LoginWithTelegramInput(
            auth_data=body.auth_data,
            ip_address=body.ip_address,
            user_agent=request.headers.get("user-agent"),
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    _set_auth_cookies(response, output.access_token, output.refresh_token)
    _no_store(response)
    return TokenOut(
        access_token=output.access_token,
        refresh_token=_refresh_token_for_body(output.refresh_token),
        user_id=str(output.user_id),
        expires_in=output.expires_in,
        tenant_id=output.tenant_id or "",
        is_new_user=output.is_new_user,
    )


@router.post("/google", response_model=TokenOut, response_model_exclude_none=True)
async def login_google(
    body: LoginGoogleIn,
    request: Request,
    response: Response,
    login_uc: LoginWithGoogleUseCase | None = Depends(get_login_with_google_use_case),
) -> TokenOut:
    """Authenticate via Google OAuth 2.0 ID token."""
    await check_auth_rate_limit(request, "google-login")
    if login_uc is None:
        raise http_error(AppError.UNAVAILABLE)
    result = await login_uc(
        LoginWithGoogleInput(
            id_token=body.id_token,
            ip_address=body.ip_address,
            user_agent=request.headers.get("user-agent"),
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    _set_auth_cookies(response, output.access_token, output.refresh_token)
    _no_store(response)
    return TokenOut(
        access_token=output.access_token,
        refresh_token=_refresh_token_for_body(output.refresh_token),
        user_id=str(output.user_id),
        expires_in=output.expires_in,
        tenant_id=output.tenant_id or "",
        is_new_user=output.is_new_user,
    )


@router.post("/refresh", response_model=TokenOut, response_model_exclude_none=True)
async def refresh_token(
    body: RefreshTokenIn,
    response: Response,
    request: Request,
    refresh_uc: RefreshSessionUseCase = Depends(get_refresh_session_use_case),
) -> TokenOut:
    """Refresh an expired access token using a valid refresh token.

    Rate-limited per client IP and per session (``sid`` claim, unverified —
    the use case verifies) with a lenient budget (F6).

    V-001 / 5.6: the refresh token may arrive either in the request body
    (legacy/interim clients) or in the ``bayan_refresh`` httpOnly cookie.
    Cookie takes precedence when the body carries no token.
    """
    _enforce_trusted_origin_for_cookie_auth(request)
    refresh_token = body.refresh_token or request.cookies.get("bayan_refresh") or ""
    if not refresh_token:
        raise http_error(AppError.TOKEN_INVALID, detail="Invalid or expired refresh token.")
    await check_auth_rate_limit(
        request,
        "refresh",
        subject=refresh_session_subject(refresh_token),
    )
    result = await refresh_uc(
        RefreshSessionInput(
            refresh_token=refresh_token,
        )
    )
    if result.is_err():
        err = result.unwrap_err()
        AUTH_REFRESH_TOTAL.labels(result="error").inc()
        if err == AppError.TOKEN_INVALID:
            AUTH_REFRESH_REUSE_DETECTED_TOTAL.inc()
        # F-001 (5.6.1): return a single generic body for every refresh
        # failure so an attacker cannot distinguish invalid vs. expired vs.
        # reused refresh tokens (reuse detection stays internal/metric-only).
        raise http_error(AppError.TOKEN_INVALID, detail="Invalid or expired refresh token.")
    AUTH_REFRESH_TOTAL.labels(result="success").inc()
    output = result.unwrap()
    _set_auth_cookies(response, output.access_token, output.refresh_token)
    _no_store(response)
    return TokenOut(
        access_token=output.access_token,
        refresh_token=_refresh_token_for_body(output.refresh_token),
        user_id=str(output.user_id),
        expires_in=output.expires_in,
        tenant_id=output.tenant_id,
        is_new_user=False,
    )


@router.post("/logout", response_model=LogoutOut)
async def logout(
    body: LogoutIn | None = None,
    request: Request = None,
    response: Response = None,
    logout_uc: LogoutUseCase = Depends(get_logout_use_case),
    current_user: UserId = Depends(get_current_user),
) -> LogoutOut:
    """Revoke an active session."""
    if request is None or response is None:
        raise http_error(AppError.INVALID_INPUT)
    _enforce_trusted_origin_for_cookie_auth(request)
    # H-001: Extract access token from Authorization header for blacklisting
    access_token = None
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        access_token = auth_header[7:]

    # V-001 / 5.6: the refresh token may arrive in the httpOnly cookie
    # (now path-scoped to ``/`` so it is also delivered to ``/auth/logout``).
    refresh_token = (body.refresh_token if body else None) or request.cookies.get("bayan_refresh")

    result = await logout_uc(
        LogoutInput(
            refresh_token=refresh_token,
            access_token=access_token,
            user_id=current_user,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())

    # Clear auth cookies on logout (legacy + current scope/attributes).
    _clear_auth_cookies(response)

    # F-15: evict this user's idempotency-cache entries so an old
    # Idempotency-Key cannot replay a cached response post-logout.
    redis = getattr(request.app.state, "redis", None)
    if redis is not None:
        from presentation.api.observability import clear_idempotency_cache_for_user

        await clear_idempotency_cache_for_user(
            redis,
            str(current_user),
            str(getattr(request.state, "tenant_id", "default")),
        )

    _no_store(response)
    return LogoutOut(was_revoked=result.unwrap().was_revoked)


@router.post("/login", response_model=TokenOut, response_model_exclude_none=True)
async def login_password(
    body: LoginPasswordIn,
    request: Request,
    response: Response,
    login_uc: LoginWithPasswordUseCase = Depends(get_login_with_password_use_case),
):
    """Authenticate via email + password.

    Returns either full tokens or a 2FA challenge token.
    """
    await check_auth_rate_limit(request, "login")
    result = await login_uc(
        LoginWithPasswordInput(
            email=body.email,
            password=body.password,
        )
    )
    if result.is_err():
        err = result.unwrap_err()
        # F-001 (5.6.2): bad credentials return a neutral body with the same
        # shape as the 2FA challenge, so an attacker cannot learn whether an
        # account exists or whether 2FA is enabled from this response alone.
        if err == AppError.UNAUTHENTICATED:
            _no_store(response)
            return {"requires_2fa": False, "challenge_token": ""}
        raise http_error(err)
    output = result.unwrap()

    # C-001: Return 2FA challenge if 2FA is enabled.
    # The challenge body deliberately omits user_id (F-001 / 5.6.2).
    if output.requires_2fa:
        _no_store(response)
        return {
            "requires_2fa": True,
            "challenge_token": output.challenge_token,
        }

    _set_auth_cookies(response, output.access_token, output.refresh_token)
    _no_store(response)
    return TokenOut(
        access_token=output.access_token,
        refresh_token=_refresh_token_for_body(output.refresh_token),
        user_id=str(output.user_id),
        expires_in=output.expires_in,
        tenant_id=output.tenant_id or "",
        is_new_user=output.is_new_user,
    )


@router.post("/register", response_model=RegisterOut, status_code=201)
async def register(
    body: RegisterIn,
    request: Request,
    register_uc: RegisterUserUseCase = Depends(get_register_user_use_case),
) -> RegisterOut:
    """Register a new user + tenant and send a verification code."""
    await check_auth_rate_limit(request, "register")
    result = await register_uc(
        RegisterUserInput(
            email=body.email,
            password=body.password,
            display_name=body.name,
            tenant_name=body.tenant_name,
            language=body.language,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return RegisterOut(
        user_id=str(output.user_id),
        tenant_id=str(output.tenant_id),
        message=output.message,
        email_verified=output.email_verified,
    )


@router.post("/verify-email", response_model=VerifyEmailOut)
async def verify_email(
    body: VerifyEmailIn,
    request: Request,
    confirm_uc: ConfirmEmailUseCase = Depends(get_confirm_email_use_case),
) -> VerifyEmailOut:
    """Confirm email with a verification code."""
    await check_auth_rate_limit(request, "verify-email")
    result = await confirm_uc(
        ConfirmEmailInput(
            email=body.email,
            code=body.code,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return VerifyEmailOut(verified=output.verified, user_id=str(output.user_id))


@router.post("/resend-verification", response_model=ResendVerificationOut)
async def resend_verification(
    body: ResendVerificationIn,
    request: Request,
    resend_uc: SendVerificationEmailUseCase = Depends(get_resend_verification_use_case),
) -> ResendVerificationOut:
    """Resend the verification code to the user's email."""
    await check_auth_rate_limit(request, "resend-verification", subject=body.email.lower() or None)
    result = await resend_uc(
        SendVerificationEmailInput(
            email=body.email,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return ResendVerificationOut(message=output.message)


@router.post("/link-email", response_model=LinkEmailOut)
async def link_email(
    body: LinkEmailIn,
    request: Request,
    current_user: UserId = Depends(get_current_user),
    link_uc: LinkEmailUseCase = Depends(get_link_email_use_case),
) -> LinkEmailOut:
    """Link an email + password to an existing account (e.g. Telegram users)."""
    await check_auth_rate_limit(request, "link-email", subject=str(current_user))
    result = await link_uc(
        LinkEmailInput(
            user_id=current_user,
            email=body.email,
            password=body.password,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return LinkEmailOut(
        user_id=str(output.user_id),
        message=output.message,
    )


def _get_export_deps(
    container: object = Depends(get_container),
) -> tuple[UserRepo, SessionRepo, AuditRepo]:
    user_repo = resolve_dep(container, UserRepo, "UserRepo")  # type: ignore[type-abstract]
    session_repo = resolve_dep(container, SessionRepo, "SessionRepo")  # type: ignore[type-abstract]
    audit_repo = resolve_dep(container, AuditRepo, "AuditRepo")  # type: ignore[type-abstract]
    return user_repo, session_repo, audit_repo


@router.post("/export-data", response_model=ExportDataOut)
async def export_data(
    current_user: UserId = Depends(get_current_user),
    request: Request = None,
    deps: tuple[UserRepo, SessionRepo, AuditRepo] = Depends(_get_export_deps),
) -> ExportDataOut:
    """Export the current user's data (GDPR data portability).

    Returns user profile, active sessions, and audit events.
    """
    if request is not None:
        await check_auth_rate_limit(request, "export-data", subject=str(current_user))
    user_repo, session_repo, audit_repo = deps

    user_result = await user_repo.get_by_id(current_user)
    if user_result.is_err():
        raise http_error(user_result.unwrap_err())
    user = user_result.unwrap()

    sessions_result = await session_repo.get_active_by_user_id(current_user)
    sessions: list[dict[str, object]] = []
    if sessions_result.is_ok():
        sessions = [
            {
                "id": str(s.id),
                "ip_address": getattr(s, "ip_address", None),
                "issued_at": getattr(s, "issued_at", None),
            }
            for s in sessions_result.unwrap()
        ]

    audit_events: list[dict[str, object]] = []
    try:
        events_result = await audit_repo.get_events_by_actor(str(current_user), limit=100)
        if events_result.is_ok():
            events, _total = events_result.unwrap()
            audit_events = [
                {
                    "id": ev.id,
                    "action": ev.action,
                    "timestamp": ev.timestamp.isoformat() if ev.timestamp else "",
                    "metadata": ev.metadata,
                }
                for ev in events
            ]
    except Exception:
        logger.debug("Audit events not available for GDPR export", exc_info=True)

    return ExportDataOut(
        user_id=str(current_user),
        email=user.email or "",
        display_name=user.display_name or "",
        language=user.language or "ar",
        created_at=user.created_at.isoformat() if user.created_at else utc_now().isoformat(),
        tenant_id=str(user.tenant_id) if user.tenant_id else None,
        sessions=sessions,
        audit_events=audit_events,
    )


# ── Phase 3.1: Password Reset ───────────────────────────────────────────────


@router.post("/forgot-password", response_model=ForgotPasswordOut)
async def forgot_password(
    body: ForgotPasswordIn,
    request: Request,
    forgot_uc: ForgotPasswordUseCase = Depends(get_forgot_password_use_case),
) -> ForgotPasswordOut:
    """Request a password reset email (always 200 — no user enumeration)."""
    await check_auth_rate_limit(request, "forgot-password")
    result = await forgot_uc(ForgotPasswordInput(email=body.email))
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return ForgotPasswordOut(message=output.message)


@router.post("/reset-password", response_model=ResetPasswordOut)
async def reset_password(
    body: ResetPasswordIn,
    request: Request,
    reset_uc: ResetPasswordUseCase = Depends(get_reset_password_use_case),
) -> ResetPasswordOut:
    """Reset password using a valid reset token."""
    await check_auth_rate_limit(request, "reset-password")
    result = await reset_uc(
        ResetPasswordInput(
            token=body.token,
            new_password=body.new_password,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return ResetPasswordOut(message=output.message)


# ── Phase 3.3: 2FA Auth Challenge ───────────────────────────────────────────


@router.post("/2fa", response_model=Auth2faOut, response_model_exclude_none=True)
async def auth_2fa(
    body: Auth2faIn,
    request: Request,
    response: Response,
    verify_2fa_uc: Verify2faLoginUseCase = Depends(get_verify_2fa_login_use_case),
    jwt_port: JwtPort = Depends(get_jwt_port),
) -> Auth2faOut:
    """Complete 2FA authentication during login (TOTP or recovery code).

    C-001: challenge_token is now a signed short-lived JWT, not a raw user_id.
    """
    await check_auth_rate_limit(request, "2fa")
    try:
        claims = await jwt_port.verify_challenge_token(
            body.challenge_token,
            device=_device_fingerprint(request),
        )
    except (TokenExpiredError, TokenInvalidError) as err:
        raise http_error(AppError.TOKEN_INVALID) from err

    user_id = mk_user_id(claims.sub)

    result = await verify_2fa_uc(
        Verify2faLoginInput(
            user_id=user_id,
            code=body.code,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    _set_auth_cookies(response, output.access_token, output.refresh_token)
    _no_store(response)
    return Auth2faOut(
        access_token=output.access_token,
        refresh_token=_refresh_token_for_body(output.refresh_token),
        user_id=str(output.user_id),
        expires_in=output.expires_in,
        tenant_id=output.tenant_id,
    )


# ── F6.1: Email OTP 2FA ─────────────────────────────────────────────────────


@router.post("/otp/send", response_model=SendOtpOut)
async def send_otp(
    body: SendOtpIn,
    request: Request,
    send_otp_uc: SendOtpLoginUseCase = Depends(get_send_otp_login_use_case),
    jwt_port: JwtPort = Depends(get_jwt_port),
    container: Any = Depends(get_container),
) -> SendOtpOut:
    """Send a 6-digit OTP code to the user's email for 2FA login.

    Requires a valid challenge_token from the initial login response.
    """
    await check_auth_rate_limit(request, "otp-send")
    try:
        claims = await jwt_port.verify_challenge_token(
            body.challenge_token,
            device=_device_fingerprint(request),
        )
    except (TokenExpiredError, TokenInvalidError) as err:
        raise http_error(AppError.TOKEN_INVALID) from err

    user_id = mk_user_id(claims.sub)

    user_repo = resolve_dep(container, UserRepo, "UserRepo")
    user_result = await user_repo.get_by_id(user_id)
    if user_result.is_err():
        raise http_error(AppError.NOT_FOUND)
    user = user_result.unwrap()

    result = await send_otp_uc(
        SendOtpLoginInput(
            user_id=user_id,
            email=user.email or "",
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return SendOtpOut(
        message=output.message,
        expires_in=output.expires_in,
    )


@router.post("/otp/verify", response_model=VerifyOtpOut, response_model_exclude_none=True)
async def verify_otp(
    body: VerifyOtpIn,
    request: Request,
    response: Response,
    verify_otp_uc: VerifyOtpLoginUseCase = Depends(get_verify_otp_login_use_case),
    jwt_port: JwtPort = Depends(get_jwt_port),
) -> VerifyOtpOut:
    """Verify the email OTP code and complete 2FA login.

    Returns full session tokens on success.
    """
    await check_auth_rate_limit(request, "otp-verify")
    try:
        claims = await jwt_port.verify_challenge_token(
            body.challenge_token,
            device=_device_fingerprint(request),
        )
    except (TokenExpiredError, TokenInvalidError) as err:
        raise http_error(AppError.TOKEN_INVALID) from err

    user_id = mk_user_id(claims.sub)

    result = await verify_otp_uc(
        VerifyOtpLoginInput(
            user_id=user_id,
            code=body.code,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    _set_auth_cookies(response, output.access_token, output.refresh_token)
    _no_store(response)
    return VerifyOtpOut(
        access_token=output.access_token,
        refresh_token=_refresh_token_for_body(output.refresh_token),
        user_id=str(output.user_id),
        expires_in=output.expires_in,
        tenant_id=output.tenant_id,
    )
