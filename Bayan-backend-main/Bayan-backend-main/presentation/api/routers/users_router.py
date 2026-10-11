from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, EmailStr, Field

from application.ports.repositories.audit_repo import AuditRepo
from application.ports.repositories.recovery_code_repo import RecoveryCodeRepo
from application.ports.repositories.totp_repo import TotpRepo
from application.ports.repositories.user_repo import UserRepo
from application.use_cases.auth.change_email_use_case import (
    ChangeEmailInput,
    ChangeEmailUseCase,
)
from application.use_cases.auth.change_password_use_case import (
    ChangePasswordInput,
    ChangePasswordUseCase,
)
from application.use_cases.auth.confirm_email_change_use_case import (
    ConfirmEmailChangeInput,
    ConfirmEmailChangeUseCase,
)
from application.use_cases.auth.disable_2fa_use_case import (
    Disable2faInput,
    Disable2faUseCase,
)
from application.use_cases.auth.request_account_deletion_use_case import (
    RequestAccountDeletionInput,
    RequestAccountDeletionUseCase,
)
from application.use_cases.auth.setup_2fa_use_case import (
    Setup2faInput,
    Setup2faUseCase,
)
from application.use_cases.auth.verify_2fa_use_case import (
    Verify2faInput,
    Verify2faUseCase,
)
from application.use_cases.profile.get_login_history_use_case import (
    GetLoginHistoryInput,
    GetLoginHistoryUseCase,
)
from application.use_cases.profile.get_preferences_use_case import (
    GetPreferencesInput,
    GetPreferencesUseCase,
)
from application.use_cases.profile.get_profile_use_case import (
    GetProfileInput,
    GetProfileUseCase,
)
from application.use_cases.profile.get_user_activity_use_case import (
    GetUserActivityInput,
    GetUserActivityUseCase,
)
from application.use_cases.profile.get_user_stats_use_case import (
    GetUserStatsInput,
    GetUserStatsUseCase,
)
from application.use_cases.profile.update_preferences_use_case import (
    UpdatePreferencesInput,
    UpdatePreferencesUseCase,
)
from application.use_cases.profile.update_profile_use_case import (
    UpdateProfileInput,
    UpdateProfileUseCase,
)
from application.use_cases.profile.upload_avatar_use_case import (
    UploadAvatarInput,
    UploadAvatarUseCase,
)
from config import get_auth_settings
from presentation.api.auth_deps import get_current_user
from presentation.api.dependencies import (
    get_change_email_use_case,
    get_change_password_use_case,
    get_confirm_email_change_use_case,
    get_container,
    get_disable_2fa_use_case,
    get_get_profile_use_case,
    get_login_history_use_case,
    get_preferences_use_case,
    get_setup_2fa_use_case,
    get_update_preferences_use_case,
    get_update_profile_use_case,
    get_upload_avatar_use_case,
    get_user_activity_use_case,
    get_user_stats_use_case,
    get_verify_2fa_use_case,
    http_error,
    resolve_dep,
)
from shared.ids import UserId
from shared.time_utils import utc_now

logger = logging.getLogger("bayan.api.users")

router = APIRouter(prefix="/users", tags=["users"])


def get_user_repo(container: object = Depends(get_container)) -> UserRepo:
    return resolve_dep(container, UserRepo, "UserRepo")  # type: ignore[type-abstract]


def get_audit_repo(container: object = Depends(get_container)) -> AuditRepo:
    return resolve_dep(container, AuditRepo, "AuditRepo")  # type: ignore[type-abstract]


def get_totp_repo(container: object = Depends(get_container)) -> TotpRepo:
    return resolve_dep(container, TotpRepo, "TotpRepo")  # type: ignore[type-abstract]


def get_recovery_code_repo(container: object = Depends(get_container)) -> RecoveryCodeRepo:
    return resolve_dep(container, RecoveryCodeRepo, "RecoveryCodeRepo")  # type: ignore[type-abstract]


def get_request_account_deletion_use_case(
    container: object = Depends(get_container),
) -> RequestAccountDeletionUseCase:
    return resolve_dep(container, RequestAccountDeletionUseCase, "RequestAccountDeletionUseCase")


# ── Schemas ──────────────────────────────────────────────────────────────


class UserMeOut(BaseModel):
    id: str
    email: str | None = None
    display_name: str = ""
    avatar_url: str | None = None
    language: str = "ar"
    status: str
    tenant_id: str
    email_verified: bool = False
    created_at: str = ""


class ProfileMembershipOut(BaseModel):
    tenant_id: str
    tier: str
    limits: dict[str, Any] = Field(default_factory=dict)


class ProfileOut(BaseModel):
    name: str = ""
    email: str | None = None
    email_verified: bool = False
    avatar_url: str | None = None
    bio: str | None = None
    join_date: str = ""
    membership: ProfileMembershipOut | None = None


class UpdateProfileIn(BaseModel):
    name: str | None = None
    avatar_url: str | None = None
    bio: str | None = None


class UpdateProfileOut(BaseModel):
    name: str = ""
    avatar_url: str | None = None
    bio: str | None = None


class StatEntryOut(BaseModel):
    key: str
    label: str
    value: int


class StatsOut(BaseModel):
    stats: list[StatEntryOut] = Field(default_factory=list)


class ActivityEntryOut(BaseModel):
    id: str
    action: str
    description: str = ""
    created_at: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)
    timestamp: str = ""


class ActivityOut(BaseModel):
    activities: list[ActivityEntryOut] = Field(default_factory=list)
    total: int = 0


class DeleteAccountOut(BaseModel):
    scheduled: bool
    purge_at: str = ""


# ── Phase 3.1: Password Change ──────────────────────────────────────────────


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8)


class ChangePasswordOut(BaseModel):
    message: str


# ── Phase 3.2: Email Change ─────────────────────────────────────────────────


class ChangeEmailIn(BaseModel):
    new_email: EmailStr


class ChangeEmailOut(BaseModel):
    message: str


class ConfirmEmailChangeIn(BaseModel):
    code: str


class ConfirmEmailChangeOut(BaseModel):
    message: str
    email: str


# ── Phase 3.3: Two-Factor Authentication ────────────────────────────────────


class Setup2faOut(BaseModel):
    provisioning_uri: str
    recovery_codes: list[str]


class Verify2faIn(BaseModel):
    code: str = Field(min_length=6, max_length=6, description="6-digit TOTP code.")


class Verify2faOut(BaseModel):
    message: str


class Disable2faIn(BaseModel):
    code: str = Field(description="Current TOTP code or recovery code to confirm disable.")
    password: str = Field(description="Current password for re-verification (H-008).")


class Disable2faOut(BaseModel):
    message: str


class TwoFactorStatusOut(BaseModel):
    enabled: bool = False
    method: str = "none"
    backup_codes_remaining: int = 0
    confirmed_at: str | None = None


# ── Phase 3.4: Avatar Upload ────────────────────────────────────────────────


class UploadAvatarOut(BaseModel):
    avatar_url: str


# ── Phase 3.5: Login History ────────────────────────────────────────────────


class LoginHistoryEntryOut(BaseModel):
    id: str
    success: bool
    provider: str
    ip_address: str | None = None
    failure_reason: str | None = None
    attempted_at: str = ""


class LoginHistoryOut(BaseModel):
    entries: list[LoginHistoryEntryOut]


# ── Phase 3.6: User Preferences ─────────────────────────────────────────────


class PreferencesOut(BaseModel):
    prefs: dict = Field(default_factory=dict)


class UpdatePreferencesIn(BaseModel):
    prefs: dict = Field(default_factory=dict)


# ── Endpoints ────────────────────────────────────────────────────────────


@router.get("/me", response_model=UserMeOut)
async def get_me(
    current_user: UserId = Depends(get_current_user),
    user_repo: UserRepo = Depends(get_user_repo),
) -> UserMeOut:
    result = await user_repo.get_by_id(current_user)
    if result.is_err():
        raise http_error(result.unwrap_err())
    user = result.unwrap()
    return UserMeOut(
        id=str(user.id),
        email=user.email,
        display_name=user.display_name,
        avatar_url=user.avatar_url,
        language=user.language,
        status=user.status.name.lower(),
        tenant_id=str(user.tenant_id),
        email_verified=user.email_verified,
        created_at=user.created_at.isoformat() if user.created_at else "",
    )


@router.get("/me/profile", response_model=ProfileOut)
async def get_profile(
    current_user: UserId = Depends(get_current_user),
    profile_uc: GetProfileUseCase = Depends(get_get_profile_use_case),
) -> ProfileOut:
    result = await profile_uc(GetProfileInput(user_id=current_user))
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return ProfileOut(
        name=output.name,
        email=output.email,
        email_verified=output.email_verified,
        avatar_url=output.avatar_url,
        bio=output.bio,
        join_date=output.join_date,
        membership=ProfileMembershipOut(
            tenant_id=output.membership.tenant_id,
            tier=output.membership.tier,
            limits=output.membership.limits,
        )
        if output.membership
        else None,
    )


@router.put("/me/profile", response_model=UpdateProfileOut)
async def update_profile(
    body: UpdateProfileIn,
    current_user: UserId = Depends(get_current_user),
    profile_uc: UpdateProfileUseCase = Depends(get_update_profile_use_case),
) -> UpdateProfileOut:
    result = await profile_uc(
        UpdateProfileInput(
            user_id=current_user,
            name=body.name,
            avatar_url=body.avatar_url,
            bio=body.bio,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return UpdateProfileOut(
        name=output.name,
        avatar_url=output.avatar_url,
        bio=output.bio,
    )


@router.get("/me/stats", response_model=StatsOut)
async def get_my_stats(
    current_user: UserId = Depends(get_current_user),
    stats_uc: GetUserStatsUseCase = Depends(get_user_stats_use_case),
) -> StatsOut:
    result = await stats_uc(GetUserStatsInput(user_id=current_user))
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return StatsOut(stats=[StatEntryOut(key=s.key, label=s.label, value=s.value) for s in output.stats])


@router.get("/me/activity", response_model=ActivityOut)
async def get_my_activity(
    current_user: UserId = Depends(get_current_user),
    activity_uc: GetUserActivityUseCase = Depends(get_user_activity_use_case),
) -> ActivityOut:
    result = await activity_uc(GetUserActivityInput(user_id=current_user))
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return ActivityOut(
        activities=[
            ActivityEntryOut(
                id=a.id,
                action=a.action,
                description=a.metadata.get("description", a.action) if isinstance(a.metadata, dict) else a.action,
                created_at=a.timestamp,
                metadata=a.metadata,
                timestamp=a.timestamp,
            )
            for a in output.activities
        ],
        total=output.total,
    )


@router.delete("/me", response_model=DeleteAccountOut)
async def delete_my_account(
    current_user: UserId = Depends(get_current_user),
    deletion_uc: RequestAccountDeletionUseCase = Depends(get_request_account_deletion_use_case),
) -> DeleteAccountOut:
    result = await deletion_uc(RequestAccountDeletionInput(user_id=current_user))
    if result.is_err():
        raise http_error(result.unwrap_err())
    result.unwrap()
    auth_settings = get_auth_settings()
    purge_at = utc_now() + timedelta(days=auth_settings.ACCOUNT_DELETION_GRACE_DAYS)
    return DeleteAccountOut(scheduled=True, purge_at=purge_at.isoformat())


# ── Phase 3.1: Password Change ──────────────────────────────────────────────


@router.put("/me/password", response_model=ChangePasswordOut)
async def change_password(
    body: ChangePasswordIn,
    current_user: UserId = Depends(get_current_user),
    change_pw_uc: ChangePasswordUseCase = Depends(get_change_password_use_case),
) -> ChangePasswordOut:
    """Change the current user's password."""
    result = await change_pw_uc(
        ChangePasswordInput(
            user_id=current_user,
            current_password=body.current_password,
            new_password=body.new_password,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    return ChangePasswordOut(message=result.unwrap().message)


# ── Phase 3.2: Email Change ─────────────────────────────────────────────────


@router.post("/me/email/change", response_model=ChangeEmailOut)
async def change_email(
    body: ChangeEmailIn,
    current_user: UserId = Depends(get_current_user),
    change_email_uc: ChangeEmailUseCase = Depends(get_change_email_use_case),
) -> ChangeEmailOut:
    """Request an email change (sends verification to new address)."""
    result = await change_email_uc(
        ChangeEmailInput(
            user_id=current_user,
            new_email=body.new_email,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    return ChangeEmailOut(message=result.unwrap().message)


@router.post("/me/email/confirm", response_model=ConfirmEmailChangeOut)
async def confirm_email_change(
    body: ConfirmEmailChangeIn,
    current_user: UserId = Depends(get_current_user),
    confirm_uc: ConfirmEmailChangeUseCase = Depends(get_confirm_email_change_use_case),
) -> ConfirmEmailChangeOut:
    """Confirm email change with verification code."""
    result = await confirm_uc(
        ConfirmEmailChangeInput(
            user_id=current_user,
            code=body.code,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return ConfirmEmailChangeOut(message=output.message, email=output.email)


# ── Phase 3.3: Two-Factor Authentication ────────────────────────────────────


@router.get("/me/2fa/status", response_model=TwoFactorStatusOut)
async def get_2fa_status(
    current_user: UserId = Depends(get_current_user),
    totp_repo: TotpRepo = Depends(get_totp_repo),
    recovery_code_repo: RecoveryCodeRepo = Depends(get_recovery_code_repo),
) -> TwoFactorStatusOut:
    """Return the current 2FA status for the authenticated user."""
    totp_result = await totp_repo.get_by_user_id(current_user)
    if totp_result.is_err():
        raise http_error(totp_result.unwrap_err())
    totp = totp_result.unwrap()

    if totp is None or not totp.enabled:
        return TwoFactorStatusOut(enabled=False, method="none", backup_codes_remaining=0)

    codes_result = await recovery_code_repo.get_unused_by_user_id(current_user)
    if codes_result.is_err():
        raise http_error(codes_result.unwrap_err())
    remaining = len(codes_result.unwrap())

    return TwoFactorStatusOut(
        enabled=True,
        method="totp",
        backup_codes_remaining=remaining,
        confirmed_at=totp.confirmed_at.isoformat() if totp.confirmed_at else None,
    )


@router.post("/me/2fa/setup", response_model=Setup2faOut)
async def setup_2fa(
    current_user: UserId = Depends(get_current_user),
    setup_uc: Setup2faUseCase = Depends(get_setup_2fa_use_case),
) -> Setup2faOut:
    """Set up TOTP 2FA — returns provisioning URI and recovery codes."""
    result = await setup_uc(Setup2faInput(user_id=current_user))
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return Setup2faOut(
        provisioning_uri=output.provisioning_uri,
        recovery_codes=output.recovery_codes,
    )


@router.post("/me/2fa/verify", response_model=Verify2faOut)
async def verify_2fa(
    body: Verify2faIn,
    current_user: UserId = Depends(get_current_user),
    verify_uc: Verify2faUseCase = Depends(get_verify_2fa_use_case),
) -> Verify2faOut:
    """Verify a TOTP code to enable 2FA."""
    result = await verify_uc(
        Verify2faInput(
            user_id=current_user,
            code=body.code,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    return Verify2faOut(message=result.unwrap().message)


@router.post("/me/2fa/disable", response_model=Disable2faOut)
async def disable_2fa(
    body: Disable2faIn,
    current_user: UserId = Depends(get_current_user),
    disable_uc: Disable2faUseCase = Depends(get_disable_2fa_use_case),
) -> Disable2faOut:
    """Disable 2FA after verifying a current code."""
    result = await disable_uc(
        Disable2faInput(
            user_id=current_user,
            code=body.code,
            password=body.password,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    return Disable2faOut(message=result.unwrap().message)


# ── Phase 3.4: Avatar Upload ────────────────────────────────────────────────


@router.post("/me/avatar", response_model=UploadAvatarOut)
async def upload_avatar(
    current_user: UserId = Depends(get_current_user),
    file: UploadFile = File(...),
    upload_uc: UploadAvatarUseCase = Depends(get_upload_avatar_use_case),
) -> UploadAvatarOut:
    """Upload a user avatar image."""
    # Read in bounded chunks so a huge upload is rejected before it is
    # materialised in memory (mirrors the 5MB cap in UploadAvatarUseCase).
    max_avatar_bytes = 5 * 1024 * 1024
    read_chunk = 64 * 1024
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(read_chunk)
        if not chunk:
            break
        total += len(chunk)
        if total > max_avatar_bytes:
            raise HTTPException(status_code=413, detail="Avatar image exceeds the 5MB size limit")
        chunks.append(chunk)
    file_data = b"".join(chunks)
    result = await upload_uc(
        UploadAvatarInput(
            user_id=current_user,
            file_data=file_data,
            filename=file.filename or "avatar.jpg",
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    return UploadAvatarOut(avatar_url=result.unwrap().avatar_url)


# ── Phase 3.5: Login History ────────────────────────────────────────────────


@router.get("/me/login-history", response_model=LoginHistoryOut)
async def get_login_history(
    current_user: UserId = Depends(get_current_user),
    history_uc: GetLoginHistoryUseCase = Depends(get_login_history_use_case),
) -> LoginHistoryOut:
    """Get recent login events for the current user."""
    result = await history_uc(GetLoginHistoryInput(user_id=current_user))
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return LoginHistoryOut(
        entries=[
            LoginHistoryEntryOut(
                id=e.id,
                success=e.success,
                provider=e.provider,
                ip_address=e.ip_address,
                failure_reason=e.failure_reason,
                attempted_at=e.attempted_at,
            )
            for e in output.entries
        ]
    )


# ── Phase 3.6: User Preferences ─────────────────────────────────────────────


@router.get("/me/preferences", response_model=PreferencesOut)
async def get_preferences(
    current_user: UserId = Depends(get_current_user),
    prefs_uc: GetPreferencesUseCase = Depends(get_preferences_use_case),
) -> PreferencesOut:
    """Get user preferences."""
    result = await prefs_uc(GetPreferencesInput(user_id=current_user))
    if result.is_err():
        raise http_error(result.unwrap_err())
    return PreferencesOut(prefs=result.unwrap().prefs)


@router.put("/me/preferences", response_model=PreferencesOut)
async def update_preferences(
    body: UpdatePreferencesIn,
    current_user: UserId = Depends(get_current_user),
    update_prefs_uc: UpdatePreferencesUseCase = Depends(get_update_preferences_use_case),
) -> PreferencesOut:
    """Update user preferences."""
    result = await update_prefs_uc(
        UpdatePreferencesInput(
            user_id=current_user,
            prefs=body.prefs,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    return PreferencesOut(prefs=result.unwrap().prefs)
