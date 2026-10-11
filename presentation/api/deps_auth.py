"""presentation/api/deps_auth.py.

Auth-related dependency providers: JWT, sessions, roles, login, registration,
2FA, password management, API keys, etc.

Extracted from dependencies.py (944-line god object) in Stage 2.3.
"""

from __future__ import annotations

from fastapi import Depends

from application.ports.external.jwt_port import JwtPort
from application.ports.repositories.api_key_repo import ApiKeyRepo
from application.ports.repositories.role_repo import RoleRepo
from application.ports.repositories.session_repo import SessionRepo
from application.use_cases.api_keys.create_api_key_uc import CreateApiKeyUseCase
from application.use_cases.api_keys.list_api_keys_uc import ListApiKeysUseCase
from application.use_cases.api_keys.revoke_api_key_uc import RevokeApiKeyUseCase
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
from application.use_cases.auth.refresh_session_use_case import RefreshSessionUseCase
from application.use_cases.auth.register_user_uc import RegisterUserUseCase
from application.use_cases.auth.reset_password_use_case import ResetPasswordUseCase
from application.use_cases.auth.resolve_identity_use_case import ResolveIdentityUseCase
from application.use_cases.auth.revoke_role_use_case import RevokeRoleUseCase
from application.use_cases.auth.send_otp_login_uc import SendOtpLoginUseCase
from application.use_cases.auth.send_verification_email_uc import SendVerificationEmailUseCase
from application.use_cases.auth.setup_2fa_use_case import Setup2faUseCase
from application.use_cases.auth.verify_2fa_login_use_case import Verify2faLoginUseCase
from application.use_cases.auth.verify_2fa_use_case import Verify2faUseCase
from application.use_cases.auth.verify_otp_login_uc import VerifyOtpLoginUseCase
from presentation.api.deps_core import get_container, resolve_dep

# ── Auth providers (BAYAN AUTH MIGRATION — Phase 9) ─────────────────────────


def get_jwt_port(container: object = Depends(get_container)) -> JwtPort:
    """Resolve the JwtPort from the DI container."""
    return resolve_dep(container, JwtPort, "JwtPort")  # type: ignore[type-abstract]


def get_session_repo(container: object = Depends(get_container)) -> SessionRepo:
    """Resolve the SessionRepo from the DI container."""
    return resolve_dep(container, SessionRepo, "SessionRepo")  # type: ignore[type-abstract]


def get_role_repo(container: object = Depends(get_container)) -> RoleRepo:
    """Resolve the RoleRepo from the DI container."""
    return resolve_dep(container, RoleRepo, "RoleRepo")  # type: ignore[type-abstract]


def get_resolve_identity_use_case(
    container: object = Depends(get_container),
) -> ResolveIdentityUseCase:
    """Resolve ResolveIdentityUseCase from the DI container."""
    return resolve_dep(container, ResolveIdentityUseCase, "ResolveIdentityUseCase")


def get_issue_session_use_case(
    container: object = Depends(get_container),
) -> IssueSessionUseCase:
    """Resolve IssueSessionUseCase from the DI container."""
    return resolve_dep(container, IssueSessionUseCase, "IssueSessionUseCase")


def get_login_with_telegram_use_case(
    container: object = Depends(get_container),
) -> LoginWithTelegramUseCase:
    """Resolve LoginWithTelegramUseCase from the DI container."""
    return resolve_dep(container, LoginWithTelegramUseCase, "LoginWithTelegramUseCase")


def get_login_with_google_use_case(
    container: object = Depends(get_container),
) -> LoginWithGoogleUseCase | None:
    """Resolve LoginWithGoogleUseCase from the DI container (returns None if not configured)."""
    try:
        return resolve_dep(container, LoginWithGoogleUseCase, "LoginWithGoogleUseCase")
    except Exception:
        return None


def get_login_with_password_use_case(
    container: object = Depends(get_container),
) -> LoginWithPasswordUseCase:
    """Resolve LoginWithPasswordUseCase from the DI container."""
    return resolve_dep(container, LoginWithPasswordUseCase, "LoginWithPasswordUseCase")


def get_refresh_session_use_case(
    container: object = Depends(get_container),
) -> RefreshSessionUseCase:
    """Resolve RefreshSessionUseCase from the DI container."""
    return resolve_dep(container, RefreshSessionUseCase, "RefreshSessionUseCase")


def get_logout_use_case(
    container: object = Depends(get_container),
) -> LogoutUseCase:
    """Resolve LogoutUseCase from the DI container."""
    return resolve_dep(container, LogoutUseCase, "LogoutUseCase")


def get_list_sessions_use_case(
    container: object = Depends(get_container),
) -> ListSessionsUseCase:
    """Resolve ListSessionsUseCase from the DI container."""
    return resolve_dep(container, ListSessionsUseCase, "ListSessionsUseCase")


def get_permission_service(
    container: object = Depends(get_container),
) -> PermissionService:
    """Resolve PermissionService from the DI container."""
    return resolve_dep(container, PermissionService, "PermissionService")


def get_check_permission_use_case(
    container: object = Depends(get_container),
) -> CheckPermissionUseCase:
    """Resolve CheckPermissionUseCase from the DI container."""
    return resolve_dep(container, CheckPermissionUseCase, "CheckPermissionUseCase")


def get_assign_role_use_case(
    container: object = Depends(get_container),
) -> AssignRoleUseCase:
    """Resolve AssignRoleUseCase from the DI container."""
    return resolve_dep(container, AssignRoleUseCase, "AssignRoleUseCase")


def get_revoke_role_use_case(
    container: object = Depends(get_container),
) -> RevokeRoleUseCase:
    """Resolve RevokeRoleUseCase from the DI container."""
    return resolve_dep(container, RevokeRoleUseCase, "RevokeRoleUseCase")


def get_list_roles_use_case(
    container: object = Depends(get_container),
) -> ListRolesUseCase:
    """Resolve ListRolesUseCase from the DI container."""
    return resolve_dep(container, ListRolesUseCase, "ListRolesUseCase")


# ── S5: Registration & Email Verification providers ──────────────────────────


def get_register_user_use_case(
    container: object = Depends(get_container),
) -> RegisterUserUseCase:
    """Resolve RegisterUserUseCase from the DI container."""
    return resolve_dep(container, RegisterUserUseCase, "RegisterUserUseCase")


def get_confirm_email_use_case(
    container: object = Depends(get_container),
) -> ConfirmEmailUseCase:
    """Resolve ConfirmEmailUseCase from the DI container."""
    return resolve_dep(container, ConfirmEmailUseCase, "ConfirmEmailUseCase")


def get_resend_verification_use_case(
    container: object = Depends(get_container),
) -> SendVerificationEmailUseCase:
    """Resolve SendVerificationEmailUseCase from the DI container."""
    return resolve_dep(container, SendVerificationEmailUseCase, "SendVerificationEmailUseCase")


def get_link_email_use_case(
    container: object = Depends(get_container),
) -> LinkEmailUseCase:
    """Resolve LinkEmailUseCase from the DI container."""
    return resolve_dep(container, LinkEmailUseCase, "LinkEmailUseCase")


# ── S14: API Key Management providers ─────────────────────────────────────────


def get_create_api_key_use_case(
    container: object = Depends(get_container),
) -> CreateApiKeyUseCase:
    """Resolve CreateApiKeyUseCase from the DI container."""
    return resolve_dep(container, CreateApiKeyUseCase, "CreateApiKeyUseCase")


def get_list_api_keys_use_case(
    container: object = Depends(get_container),
) -> ListApiKeysUseCase:
    """Resolve ListApiKeysUseCase from the DI container."""
    return resolve_dep(container, ListApiKeysUseCase, "ListApiKeysUseCase")


def get_revoke_api_key_use_case(
    container: object = Depends(get_container),
) -> RevokeApiKeyUseCase:
    """Resolve RevokeApiKeyUseCase from the DI container."""
    return resolve_dep(container, RevokeApiKeyUseCase, "RevokeApiKeyUseCase")


def get_api_key_repo(
    container: object = Depends(get_container),
) -> ApiKeyRepo:
    """Resolve ApiKeyRepo from the DI container."""
    return resolve_dep(container, ApiKeyRepo, "ApiKeyRepo")  # type: ignore[type-abstract]


# ── Phase 3: Account Security providers ────────────────────────────────────


def get_forgot_password_use_case(
    container: object = Depends(get_container),
) -> ForgotPasswordUseCase:
    return resolve_dep(container, ForgotPasswordUseCase, "ForgotPasswordUseCase")


def get_reset_password_use_case(
    container: object = Depends(get_container),
) -> ResetPasswordUseCase:
    return resolve_dep(container, ResetPasswordUseCase, "ResetPasswordUseCase")


def get_change_password_use_case(
    container: object = Depends(get_container),
) -> ChangePasswordUseCase:
    return resolve_dep(container, ChangePasswordUseCase, "ChangePasswordUseCase")


def get_change_email_use_case(
    container: object = Depends(get_container),
) -> ChangeEmailUseCase:
    return resolve_dep(container, ChangeEmailUseCase, "ChangeEmailUseCase")


def get_confirm_email_change_use_case(
    container: object = Depends(get_container),
) -> ConfirmEmailChangeUseCase:
    return resolve_dep(container, ConfirmEmailChangeUseCase, "ConfirmEmailChangeUseCase")


def get_setup_2fa_use_case(
    container: object = Depends(get_container),
) -> Setup2faUseCase:
    return resolve_dep(container, Setup2faUseCase, "Setup2faUseCase")


def get_verify_2fa_use_case(
    container: object = Depends(get_container),
) -> Verify2faUseCase:
    return resolve_dep(container, Verify2faUseCase, "Verify2faUseCase")


def get_verify_2fa_login_use_case(
    container: object = Depends(get_container),
) -> Verify2faLoginUseCase:
    return resolve_dep(container, Verify2faLoginUseCase, "Verify2faLoginUseCase")


def get_disable_2fa_use_case(
    container: object = Depends(get_container),
) -> Disable2faUseCase:
    return resolve_dep(container, Disable2faUseCase, "Disable2faUseCase")


def get_send_otp_login_use_case(
    container: object = Depends(get_container),
) -> SendOtpLoginUseCase:
    return resolve_dep(container, SendOtpLoginUseCase, "SendOtpLoginUseCase")


def get_verify_otp_login_use_case(
    container: object = Depends(get_container),
) -> VerifyOtpLoginUseCase:
    return resolve_dep(container, VerifyOtpLoginUseCase, "VerifyOtpLoginUseCase")
