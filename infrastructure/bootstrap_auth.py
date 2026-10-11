"""infrastructure/bootstrap_auth.py.

Auth infrastructure, adapters, and use cases wiring.
Extracted from bootstrap.py to reduce the 1870-line monolith.

BAYAN AUTH MIGRATION — Phase 11
Phase markers preserved from original bootstrap.py for traceability.
"""

from __future__ import annotations

import logging
from typing import Any

from redis.asyncio import Redis

from application.auth.identity_resolver import IdentityResolverPort
from application.ports.external.email_port import EmailPort
from application.ports.external.jwt_port import JwtPort
from application.ports.external.quota_port import QuotaPort
from application.ports.external.token_store_port import TokenStorePort
from application.ports.repositories.identity_repo import IdentityRepo
from application.ports.repositories.recovery_code_repo import RecoveryCodeRepo
from application.ports.repositories.role_repo import RoleRepo
from application.ports.repositories.session_repo import SessionRepo
from application.ports.repositories.totp_repo import TotpRepo
from application.use_cases.auth.assign_role_use_case import AssignRoleUseCase
from application.use_cases.auth.change_email_use_case import ChangeEmailUseCase
from application.use_cases.auth.change_password_use_case import ChangePasswordUseCase
from application.use_cases.auth.check_permission_use_case import CheckPermissionUseCase
from application.use_cases.auth.confirm_email_change_use_case import ConfirmEmailChangeUseCase
from application.use_cases.auth.confirm_email_uc import ConfirmEmailUseCase
from application.use_cases.auth.disable_2fa_use_case import Disable2faUseCase
from application.use_cases.auth.forgot_password_use_case import ForgotPasswordUseCase
from application.use_cases.auth.issue_session_use_case import IssueSessionUseCase
from application.use_cases.auth.link_email_uc import LinkEmailUseCase
from application.use_cases.auth.list_roles_use_case import ListRolesUseCase
from application.use_cases.auth.list_sessions_use_case import ListSessionsUseCase
from application.use_cases.auth.login_with_google_use_case import LoginWithGoogleUseCase
from application.use_cases.auth.login_with_password_use_case import LoginWithPasswordUseCase
from application.use_cases.auth.login_with_telegram_use_case import LoginWithTelegramUseCase
from application.use_cases.auth.logout_use_case import LogoutUseCase
from application.use_cases.auth.permission_service import PermissionService
from application.use_cases.auth.purge_expired_accounts_use_case import PurgeExpiredAccountsUseCase
from application.use_cases.auth.refresh_provider_data_use_case import RefreshProviderDataUseCase
from application.use_cases.auth.refresh_session_use_case import RefreshSessionUseCase
from application.use_cases.auth.register_user_uc import RegisterUserUseCase
from application.use_cases.auth.request_account_deletion_use_case import RequestAccountDeletionUseCase
from application.use_cases.auth.reset_password_use_case import ResetPasswordUseCase
from application.use_cases.auth.resolve_identity_use_case import ResolveIdentityUseCase
from application.use_cases.auth.restore_account_use_case import RestoreAccountUseCase
from application.use_cases.auth.revoke_role_use_case import RevokeRoleUseCase
from application.use_cases.auth.send_verification_email_uc import SendVerificationEmailUseCase
from application.use_cases.auth.setup_2fa_use_case import Setup2faUseCase
from application.use_cases.auth.verify_2fa_login_use_case import Verify2faLoginUseCase
from application.use_cases.auth.verify_2fa_use_case import Verify2faUseCase
from config import get_auth_settings
from config.settings import get_settings
from infrastructure.adapters.argon2_hasher import Argon2Hasher
from infrastructure.adapters.email_adapter import SmtpEmailAdapter
from infrastructure.adapters.google_oauth_adapter import GoogleOAuthAdapter
from infrastructure.adapters.identity_resolver_adapter import SqlalchemyIdentityResolver
from infrastructure.adapters.jwt_adapter import JwtAdapter
from infrastructure.adapters.redis_quota_enforcer import RedisQuotaEnforcer
from infrastructure.adapters.redis_token_store_adapter import RedisTokenStoreAdapter
from infrastructure.adapters.sqlalchemy_recovery_code_repo import SqlalchemyRecoveryCodeRepo
from infrastructure.adapters.sqlalchemy_totp_repo import SqlalchemyTotpRepo
from infrastructure.adapters.telegram_signature_adapter import TelegramSignatureAdapter
from infrastructure.adapters.totp_encryptor import TotpEncryptor
from infrastructure.env_helpers import require_env as _require_env
from shared.ids import UserId

logger = logging.getLogger(__name__)


class AuthResult:
    """Container for all auth-related instances created during setup."""

    def __init__(self) -> None:
        self.jwt_port: Any = None
        self.identity_resolver: Any = None
        self.hasher: Any = None
        self.email_port: EmailPort | None = None
        self.token_store: TokenStorePort | None = None
        self.token_blacklist: TokenStorePort | None = None
        self.quota_port: QuotaPort | None = None
        self.google_oauth_adapter: Any = None
        # Use cases
        self.resolve_identity_uc: Any = None
        self.issue_session_uc: Any = None
        self.login_telegram_uc: Any = None
        self.login_google_uc: Any = None
        self.login_password_uc: Any = None
        self.refresh_session_uc: Any = None
        self.logout_uc: Any = None
        self.list_sessions_uc: Any = None
        self.permission_service: Any = None
        self.check_permission_uc: Any = None
        self.assign_role_uc: Any = None
        self.revoke_role_uc: Any = None
        self.list_roles_uc: Any = None
        self.purge_accounts_uc: Any = None
        self.refresh_provider_uc: Any = None
        self.request_account_deletion_uc: Any = None
        self.restore_account_uc: Any = None
        self.register_user_uc: Any = None
        self.confirm_email_uc: Any = None
        self.send_verification_email_uc: Any = None
        self.link_email_uc: Any = None
        self.forgot_password_uc: Any = None
        self.reset_password_uc: Any = None
        self.change_password_uc: Any = None
        self.change_email_uc: Any = None
        self.confirm_email_change_uc: Any = None
        self.setup_2fa_uc: Any = None
        self.verify_2fa_uc: Any = None
        self.verify_2fa_login_uc: Any = None
        self.disable_2fa_uc: Any = None
        self.send_otp_login_uc: Any = None
        self.verify_otp_login_uc: Any = None


async def setup_auth(
    bot: Any,
    redis_client: Redis,
    auth_session_factory: Any,
    repos: Any,
    file_storage: Any,
) -> AuthResult:
    """Wire auth infrastructure, adapters, and use cases.

    BAYAN AUTH MIGRATION — Phase 11

    Parameters
    ----------
    bot:
        The bot instance (DepsBot or FakeBot).
    redis_client:
        Shared Redis client.
    auth_session_factory:
        SQLAlchemy async session factory.
    repos:
        ReposResult with all repository instances.
    file_storage:
        File storage adapter.

    Returns
    -------
    AuthResult
        All auth-related instances for registration.

    """
    _di = bot._di_container
    settings = get_settings()
    auth_settings = get_auth_settings()
    result = AuthResult()

    # ── Auth Infrastructure ───────────────────────────────────────────────
    logger.info("[Bootstrap] Initialising auth infrastructure …")

    # Token blacklist store
    result.token_blacklist = RedisTokenStoreAdapter(
        redis=redis_client,
        key_prefix="blacklist:",
    )

    result.jwt_port = JwtAdapter(
        secret_key=_require_env("JWT_SECRET_KEY"),
        # R15: pin the signing algorithm to the configured setting; the
        # allowlist enforced by AuthSettings (HS256/384/512/RS256) prevents
        # an attacker from injecting "none" or switching to an HMAC variant
        # not intended for production.
        algorithm=auth_settings.JWT_ALGORITHM,
        access_token_expire_minutes=auth_settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES,
        refresh_token_expire_days=auth_settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS,
        token_blacklist=result.token_blacklist,
    )

    result.identity_resolver = SqlalchemyIdentityResolver(
        session_factory=auth_session_factory,
        fallback_to_legacy=True,
    )

    result.hasher = Argon2Hasher()
    # F-17: API-only mode has no BOT_TOKEN — Telegram login is disabled then.
    if auth_settings.BOT_TOKEN:
        telegram_adapter = TelegramSignatureAdapter(bot_token=auth_settings.BOT_TOKEN)
    else:
        telegram_adapter = None
        logger.warning("[Bootstrap] BOT_TOKEN not set — Telegram login disabled.")

    if auth_settings.GOOGLE_OAUTH_CLIENT_ID:
        result.google_oauth_adapter = GoogleOAuthAdapter(
            client_id=auth_settings.GOOGLE_OAUTH_CLIENT_ID,
        )
    else:
        result.google_oauth_adapter = None
        logger.warning("[Bootstrap] GOOGLE_OAUTH_CLIENT_ID not set — Google login disabled.")

    # Token store + Email adapter
    result.token_store = RedisTokenStoreAdapter(
        redis=redis_client,
        key_prefix="token:",
    )
    result.email_port = SmtpEmailAdapter(
        smtp_host=auth_settings.SMTP_HOST,
        smtp_port=auth_settings.SMTP_PORT,
        smtp_user=auth_settings.SMTP_USER,
        smtp_password=auth_settings.SMTP_PASSWORD,
        from_email=auth_settings.SMTP_FROM_EMAIL,
        tls_mode=auth_settings.SMTP_TLS_MODE,
        dev_mode=not all([auth_settings.SMTP_HOST, auth_settings.SMTP_USER, auth_settings.SMTP_PASSWORD]),
    )

    # ── TOTP / Recovery-code repos + shared encryptor ─────────────────────
    # Created before password-login wiring: LoginWithPasswordUseCase requires
    # totp_repo/jwt_port to enforce 2FA at login (C-001). The single shared
    # encryptor is keyed with TOTP_ENCRYPTION_KEY so TOTP secrets are
    # AES-256-GCM encrypted at rest instead of base64.
    totp_repo = SqlalchemyTotpRepo(session_factory=auth_session_factory)
    recovery_code_repo = SqlalchemyRecoveryCodeRepo(session_factory=auth_session_factory)
    totp_encryptor = TotpEncryptor(auth_settings.TOTP_ENCRYPTION_KEY)

    # ── Auth Use Cases ────────────────────────────────────────────────────
    logger.info("[Bootstrap] Wiring auth use cases …")

    result.resolve_identity_uc = ResolveIdentityUseCase(
        user_repo=repos.auth_user_repo,
        identity_repo=repos.auth_identity_repo,
    )
    result.issue_session_uc = IssueSessionUseCase(
        session_repo=repos.auth_session_repo,
        jwt_port=result.jwt_port,
        user_repo=repos.auth_user_repo,
        hasher=result.hasher,
        session_duration_minutes=auth_settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS * 1440,
    )
    result.login_telegram_uc = LoginWithTelegramUseCase(
        telegram_adapter=telegram_adapter,
        hasher=result.hasher,
        resolve_identity_use_case=result.resolve_identity_uc,
        issue_session_use_case=result.issue_session_uc,
        user_repo=repos.auth_user_repo,
        identity_repo=repos.auth_identity_repo,
        login_event_repo=repos.auth_login_event_repo,
    )

    async def _on_google_verified(email: str, user_id: UserId) -> None:
        """Post-Google-login hook: elevate to super_admin if listed."""
        if email.lower() in settings.SUPER_ADMIN_EMAILS:
            from infrastructure.web_admin_seeder import ensure_super_admin_emails

            await ensure_super_admin_emails(
                user_repo=repos.auth_user_repo,
                role_repo=repos.auth_role_repo,
                super_admin_emails=[email],
            )

    if result.google_oauth_adapter is not None:
        result.login_google_uc = LoginWithGoogleUseCase(
            google_oauth=result.google_oauth_adapter,
            resolve_identity_use_case=result.resolve_identity_uc,
            issue_session_use_case=result.issue_session_uc,
            user_repo=repos.auth_user_repo,
            identity_repo=repos.auth_identity_repo,
            login_event_repo=repos.auth_login_event_repo,
            on_verified=_on_google_verified if settings.SUPER_ADMIN_EMAILS else None,
        )
    else:
        result.login_google_uc = None
    result.login_password_uc = LoginWithPasswordUseCase(
        user_repo=repos.auth_user_repo,
        hasher=result.hasher,
        issue_session_use_case=result.issue_session_uc,
        login_event_repo=repos.auth_login_event_repo,
        totp_repo=totp_repo,
        jwt_port=result.jwt_port,
    )
    result.refresh_session_uc = RefreshSessionUseCase(
        session_repo=repos.auth_session_repo,
        jwt_port=result.jwt_port,
        hasher=result.hasher,
        audit_repo=None,
        session_duration_minutes=auth_settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS * 1440,
    )
    result.logout_uc = LogoutUseCase(
        session_repo=repos.auth_session_repo,
        jwt_port=result.jwt_port,
        token_blacklist=result.token_blacklist,
    )
    result.list_sessions_uc = ListSessionsUseCase(session_repo=repos.auth_session_repo)
    result.permission_service = PermissionService(role_repo=repos.auth_role_repo)
    result.check_permission_uc = CheckPermissionUseCase(
        permission_service=result.permission_service,
    )
    result.assign_role_uc = AssignRoleUseCase(role_repo=repos.auth_role_repo)
    result.revoke_role_uc = RevokeRoleUseCase(role_repo=repos.auth_role_repo)
    result.list_roles_uc = ListRolesUseCase(role_repo=repos.auth_role_repo)

    # Phase 10 background job use cases
    result.purge_accounts_uc = PurgeExpiredAccountsUseCase(
        user_repo=repos.auth_user_repo,
    )
    result.refresh_provider_uc = RefreshProviderDataUseCase(
        identity_repo=repos.auth_identity_repo,
    )
    result.request_account_deletion_uc = RequestAccountDeletionUseCase(
        user_repo=repos.auth_user_repo,
    )
    result.restore_account_uc = RestoreAccountUseCase(
        user_repo=repos.auth_user_repo,
    )

    # Quota enforcement
    result.quota_port = RedisQuotaEnforcer(redis=redis_client)

    # ── Email verification use cases ──────────────────────────────────────
    logger.info("[Bootstrap] Wiring email verification use cases …")
    smtp_configured = bool(auth_settings.SMTP_HOST and auth_settings.SMTP_USER)
    result.register_user_uc = RegisterUserUseCase(
        user_repo=repos.auth_user_repo,
        tenant_repo=repos.tenant_repo,
        email_port=result.email_port,
        token_store=result.token_store,
        hasher=result.hasher,
        verification_ttl_minutes=auth_settings.VERIFICATION_CODE_EXPIRE_MINUTES,
        auto_verify=not smtp_configured,
    )

    async def _on_email_verified(email: str, user_id: UserId) -> None:
        """Post-verification hook: elevate to super_admin if listed."""
        if email.lower() in settings.SUPER_ADMIN_EMAILS:
            from infrastructure.web_admin_seeder import ensure_super_admin_emails

            await ensure_super_admin_emails(
                user_repo=repos.auth_user_repo,
                role_repo=repos.auth_role_repo,
                super_admin_emails=[email],
            )

    result.confirm_email_uc = ConfirmEmailUseCase(
        user_repo=repos.auth_user_repo,
        token_store=result.token_store,
        on_verified=_on_email_verified if settings.SUPER_ADMIN_EMAILS else None,
    )
    result.send_verification_email_uc = SendVerificationEmailUseCase(
        user_repo=repos.auth_user_repo,
        email_port=result.email_port,
        token_store=result.token_store,
        verification_ttl_minutes=auth_settings.VERIFICATION_CODE_EXPIRE_MINUTES,
    )
    result.link_email_uc = LinkEmailUseCase(
        user_repo=repos.auth_user_repo,
        email_port=result.email_port,
        token_store=result.token_store,
        hasher=result.hasher,
        verification_ttl_minutes=auth_settings.VERIFICATION_CODE_EXPIRE_MINUTES,
    )

    # ── Phase 3: Account Security use cases ───────────────────────────────
    logger.info("[Bootstrap] Wiring Phase 3 account security use cases …")

    result.forgot_password_uc = ForgotPasswordUseCase(
        user_repo=repos.auth_user_repo,
        token_store=result.token_store,
        email_port=result.email_port,
    )
    result.reset_password_uc = ResetPasswordUseCase(
        user_repo=repos.auth_user_repo,
        session_repo=repos.auth_session_repo,
        token_store=result.token_store,
        hasher=result.hasher,
    )
    result.change_password_uc = ChangePasswordUseCase(
        user_repo=repos.auth_user_repo,
        session_repo=repos.auth_session_repo,
        hasher=result.hasher,
    )
    result.change_email_uc = ChangeEmailUseCase(
        user_repo=repos.auth_user_repo,
        email_port=result.email_port,
    )
    result.confirm_email_change_uc = ConfirmEmailChangeUseCase(
        user_repo=repos.auth_user_repo,
    )
    result.setup_2fa_uc = Setup2faUseCase(
        totp_repo=totp_repo,
        recovery_code_repo=recovery_code_repo,
        user_repo=repos.auth_user_repo,
        hasher=result.hasher,
        encryptor=totp_encryptor,
    )
    result.verify_2fa_uc = Verify2faUseCase(totp_repo=totp_repo, encryptor=totp_encryptor)
    result.verify_2fa_login_uc = Verify2faLoginUseCase(
        totp_repo=totp_repo,
        recovery_code_repo=recovery_code_repo,
        issue_session_use_case=result.issue_session_uc,
        hasher=result.hasher,
        encryptor=totp_encryptor,
    )
    result.disable_2fa_uc = Disable2faUseCase(
        totp_repo=totp_repo,
        recovery_code_repo=recovery_code_repo,
        user_repo=repos.auth_user_repo,
        hasher=result.hasher,
        encryptor=totp_encryptor,
    )

    # ── F6.1: Email OTP 2FA use cases ────────────────────────────────────
    from application.use_cases.auth.send_otp_login_uc import SendOtpLoginUseCase
    from application.use_cases.auth.verify_otp_login_uc import VerifyOtpLoginUseCase

    result.send_otp_login_uc = SendOtpLoginUseCase(
        email_port=result.email_port,
        token_store=result.token_store,
        otp_ttl_seconds=300,
    )
    result.verify_otp_login_uc = VerifyOtpLoginUseCase(
        token_store=result.token_store,
        issue_session_use_case=result.issue_session_uc,
    )

    # ── Register auth repos ───────────────────────────────────────────────
    _di.register_instance(TotpRepo, totp_repo)
    _di.register_instance(RecoveryCodeRepo, recovery_code_repo)

    # ── Register auth use cases ───────────────────────────────────────────
    auth_uc_map = {
        RegisterUserUseCase: result.register_user_uc,
        ConfirmEmailUseCase: result.confirm_email_uc,
        SendVerificationEmailUseCase: result.send_verification_email_uc,
        LinkEmailUseCase: result.link_email_uc,
        ForgotPasswordUseCase: result.forgot_password_uc,
        ResetPasswordUseCase: result.reset_password_uc,
        ChangePasswordUseCase: result.change_password_uc,
        ChangeEmailUseCase: result.change_email_uc,
        ConfirmEmailChangeUseCase: result.confirm_email_change_uc,
        Setup2faUseCase: result.setup_2fa_uc,
        Verify2faUseCase: result.verify_2fa_uc,
        Verify2faLoginUseCase: result.verify_2fa_login_uc,
        SendOtpLoginUseCase: result.send_otp_login_uc,
        VerifyOtpLoginUseCase: result.verify_otp_login_uc,
        Disable2faUseCase: result.disable_2fa_uc,
    }
    for cls, inst in auth_uc_map.items():
        _di.register_instance(cls, inst)

    # ── Register auth ports & services ────────────────────────────────────
    logger.info("[Bootstrap] Registering auth ports and services …")

    _di.register_instance(JwtPort, result.jwt_port)
    _di.register_instance(IdentityRepo, repos.auth_identity_repo)
    _di.register_instance(SessionRepo, repos.auth_session_repo)
    _di.register_instance(RoleRepo, repos.auth_role_repo)

    _di.register_instance(ResolveIdentityUseCase, result.resolve_identity_uc)
    _di.register_instance(IssueSessionUseCase, result.issue_session_uc)
    _di.register_instance(LoginWithTelegramUseCase, result.login_telegram_uc)
    _di.register_instance(LoginWithPasswordUseCase, result.login_password_uc)
    if result.login_google_uc is not None:
        _di.register_instance(LoginWithGoogleUseCase, result.login_google_uc)
    _di.register_instance(RefreshSessionUseCase, result.refresh_session_uc)
    _di.register_instance(LogoutUseCase, result.logout_uc)
    _di.register_instance(ListSessionsUseCase, result.list_sessions_uc)
    _di.register_instance(PermissionService, result.permission_service)
    _di.register_instance(CheckPermissionUseCase, result.check_permission_uc)
    _di.register_instance(AssignRoleUseCase, result.assign_role_uc)
    _di.register_instance(RevokeRoleUseCase, result.revoke_role_uc)
    _di.register_instance(ListRolesUseCase, result.list_roles_uc)
    _di.register_instance(PurgeExpiredAccountsUseCase, result.purge_accounts_uc)
    _di.register_instance(RefreshProviderDataUseCase, result.refresh_provider_uc)
    _di.register_instance(RequestAccountDeletionUseCase, result.request_account_deletion_uc)
    _di.register_instance(RestoreAccountUseCase, result.restore_account_uc)
    _di.register_instance(IdentityResolverPort, result.identity_resolver)

    return result
