"""Auth use-case layer — authentication, session management, identity linking."""

from application.use_cases.auth.assign_role_use_case import (
    AssignRoleInput,
    AssignRoleOutput,
    AssignRoleUseCase,
)
from application.use_cases.auth.authenticate_use_case import (
    AuthenticateInput,
    AuthenticateOutput,
    AuthenticateUseCase,
)
from application.use_cases.auth.check_permission_use_case import (
    CheckPermissionInput,
    CheckPermissionOutput,
    CheckPermissionUseCase,
)
from application.use_cases.auth.confirm_telegram_link_use_case import (
    ConfirmTelegramLinkInput,
    ConfirmTelegramLinkOutput,
    ConfirmTelegramLinkUseCase,
)
from application.use_cases.auth.initiate_identity_merge_use_case import (
    InitiateIdentityMergeInput,
    InitiateIdentityMergeOutput,
    InitiateIdentityMergeUseCase,
)
from application.use_cases.auth.issue_session_use_case import (
    IssueSessionInput,
    IssueSessionOutput,
    IssueSessionUseCase,
)
from application.use_cases.auth.link_identity_use_case import (
    LinkIdentityInput,
    LinkIdentityOutput,
    LinkIdentityUseCase,
)
from application.use_cases.auth.list_roles_use_case import (
    ListRolesInput,
    ListRolesOutput,
    ListRolesUseCase,
)
from application.use_cases.auth.list_sessions_use_case import (
    ListSessionsInput,
    ListSessionsOutput,
    ListSessionsUseCase,
    SessionInfo,
)
from application.use_cases.auth.login_with_google_use_case import (
    LoginWithGoogleInput,
    LoginWithGoogleOutput,
    LoginWithGoogleUseCase,
)
from application.use_cases.auth.login_with_password_use_case import (
    LoginWithPasswordInput,
    LoginWithPasswordOutput,
    LoginWithPasswordUseCase,
)
from application.use_cases.auth.login_with_telegram_use_case import (
    LoginWithTelegramInput,
    LoginWithTelegramOutput,
    LoginWithTelegramUseCase,
)
from application.use_cases.auth.logout_use_case import (
    LogoutInput,
    LogoutOutput,
    LogoutUseCase,
)
from application.use_cases.auth.manage_session_use_case import (
    ManageSessionUseCase,
    RevokeSessionInput,
    ValidateSessionInput,
    ValidateSessionOutput,
)
from application.use_cases.auth.permission_service import PermissionService
from application.use_cases.auth.purge_expired_accounts_use_case import (
    PurgeExpiredAccountsInput,
    PurgeExpiredAccountsOutput,
    PurgeExpiredAccountsUseCase,
)
from application.use_cases.auth.refresh_provider_data_use_case import (
    RefreshProviderDataInput,
    RefreshProviderDataOutput,
    RefreshProviderDataUseCase,
)
from application.use_cases.auth.refresh_session_use_case import (
    RefreshSessionInput,
    RefreshSessionOutput,
    RefreshSessionUseCase,
)
from application.use_cases.auth.request_account_deletion_use_case import (
    RequestAccountDeletionInput,
    RequestAccountDeletionOutput,
    RequestAccountDeletionUseCase,
)
from application.use_cases.auth.request_telegram_link_use_case import (
    RequestTelegramLinkInput,
    RequestTelegramLinkOutput,
    RequestTelegramLinkUseCase,
)
from application.use_cases.auth.resolve_identity_use_case import (
    ResolveIdentityInput,
    ResolveIdentityOutput,
    ResolveIdentityUseCase,
)
from application.use_cases.auth.restore_account_use_case import (
    RestoreAccountInput,
    RestoreAccountOutput,
    RestoreAccountUseCase,
)
from application.use_cases.auth.revoke_role_use_case import (
    RevokeRoleInput,
    RevokeRoleOutput,
    RevokeRoleUseCase,
)
from application.use_cases.auth.verify_and_merge_use_case import (
    VerifyAndMergeInput,
    VerifyAndMergeOutput,
    VerifyAndMergeUseCase,
)

__all__ = [
    "AssignRoleInput",
    "AssignRoleOutput",
    "AssignRoleUseCase",
    "AuthenticateInput",
    "AuthenticateOutput",
    "AuthenticateUseCase",
    "CheckPermissionInput",
    "CheckPermissionOutput",
    "CheckPermissionUseCase",
    "ConfirmTelegramLinkInput",
    "ConfirmTelegramLinkOutput",
    "ConfirmTelegramLinkUseCase",
    "InitiateIdentityMergeInput",
    "InitiateIdentityMergeOutput",
    "InitiateIdentityMergeUseCase",
    "IssueSessionInput",
    "IssueSessionOutput",
    "IssueSessionUseCase",
    "LinkIdentityInput",
    "LinkIdentityOutput",
    "LinkIdentityUseCase",
    "ListRolesInput",
    "ListRolesOutput",
    "ListRolesUseCase",
    "ListSessionsInput",
    "ListSessionsOutput",
    "ListSessionsUseCase",
    "LoginWithGoogleInput",
    "LoginWithGoogleOutput",
    "LoginWithGoogleUseCase",
    "LoginWithPasswordInput",
    "LoginWithPasswordOutput",
    "LoginWithPasswordUseCase",
    "LoginWithTelegramInput",
    "LoginWithTelegramOutput",
    "LoginWithTelegramUseCase",
    "LogoutInput",
    "LogoutOutput",
    "LogoutUseCase",
    "ManageSessionUseCase",
    "PermissionService",
    "PurgeExpiredAccountsInput",
    "PurgeExpiredAccountsOutput",
    "PurgeExpiredAccountsUseCase",
    "RefreshProviderDataInput",
    "RefreshProviderDataOutput",
    "RefreshProviderDataUseCase",
    "RefreshSessionInput",
    "RefreshSessionOutput",
    "RefreshSessionUseCase",
    "RequestAccountDeletionInput",
    "RequestAccountDeletionOutput",
    "RequestAccountDeletionUseCase",
    "RequestTelegramLinkInput",
    "RequestTelegramLinkOutput",
    "RequestTelegramLinkUseCase",
    "ResolveIdentityInput",
    "ResolveIdentityOutput",
    "ResolveIdentityUseCase",
    "RestoreAccountInput",
    "RestoreAccountOutput",
    "RestoreAccountUseCase",
    "RevokeRoleInput",
    "RevokeRoleOutput",
    "RevokeRoleUseCase",
    "RevokeSessionInput",
    "SessionInfo",
    "ValidateSessionInput",
    "ValidateSessionOutput",
    "VerifyAndMergeInput",
    "VerifyAndMergeOutput",
    "VerifyAndMergeUseCase",
]
