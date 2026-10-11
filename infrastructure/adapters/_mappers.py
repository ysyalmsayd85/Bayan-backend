"""ORM ↔ Domain entity mappers for the Bayan auth domain.

BAYAN AUTH MIGRATION — Phase 4
───────────────────────────────
Pure conversion functions between SQLAlchemy ORM models and frozen
domain entities.  No I/O, no side effects — unit-testable in isolation.

Every function follows the same contract:
  ``orm_to_domain(model) -> domain_entity``
  ``domain_to_orm(entity) -> dict``  (raw column values for model constructor)
"""

from __future__ import annotations

from datetime import datetime

from domain.entities.login_event import LoginEvent
from domain.entities.role import Role
from domain.entities.tenant import Tenant
from domain.entities.user import User
from domain.entities.user_identity import UserIdentity
from domain.entities.user_profile import UserProfile
from domain.entities.user_session import UserSession
from domain.value_objects.permissions import Permission
from domain.value_objects.tenant_tier import TenantStatus, TenantTier
from domain.value_objects.user_status import UserStatus
from infrastructure.database.auth_models import (
    LoginEventModel,
    RoleModel,
    UserAccountModel,
    UserIdentityModel,
    UserProfileModel,
    UserSessionModel,
)
from infrastructure.database.tenant_models import TenantModel
from shared.ids import (
    UserId,
    mk_identity_id,
    mk_login_event_id,
    mk_role_id,
    mk_session_id,
    mk_tenant_id,
    mk_user_id,
)
from shared.time_utils import ensure_utc, to_naive_utc, utc_now

# ═══════════════════════════════════════════════════════════════════════════════
# UserAccount
# ═══════════════════════════════════════════════════════════════════════════════


def user_account_from_orm(model: UserAccountModel) -> User:
    """Map a ``UserAccountModel`` row to a ``User`` domain entity."""

    def _parse_status(raw: str) -> UserStatus:
        try:
            return UserStatus[raw.upper()]
        except (KeyError, AttributeError):
            return UserStatus.ACTIVE

    return User(
        tenant_id=mk_tenant_id(model.tenant_id),
        id=mk_user_id(model.id),
        display_name=model.display_name or "",
        avatar_url=model.avatar_url,
        email=model.email,
        email_verified=bool(model.email_verified or False),
        password_hash=model.password_hash,
        status=_parse_status(model.status),
        language=model.language or "ar",
        created_at=ensure_utc(model.created_at) if model.created_at else utc_now(),
        updated_at=ensure_utc(model.updated_at) if model.updated_at else utc_now(),
        deleted_at=ensure_utc(model.deleted_at) if model.deleted_at else None,
        pending_email=getattr(model, "pending_email", None),
        pending_email_code=getattr(model, "pending_email_code", None),
        pending_email_code_expires_at=ensure_utc(model.pending_email_code_expires_at)
        if getattr(model, "pending_email_code_expires_at", None)
        else None,
    )


def user_account_to_orm(entity: User) -> dict:
    """Convert a ``User`` domain entity to ORM column values."""
    return {
        "id": str(entity.id),
        "tenant_id": str(entity.tenant_id),
        "display_name": entity.display_name or "",
        "avatar_url": entity.avatar_url,
        "email": entity.email,
        "email_verified": entity.email_verified or False,
        "password_hash": entity.password_hash,
        "status": entity.status.name.lower() if entity.status else "unverified",
        "language": entity.language or "ar",
        "created_at": to_naive_utc(entity.created_at) if isinstance(entity.created_at, datetime) else utc_now(),
        "updated_at": to_naive_utc(utc_now()),
        "deleted_at": to_naive_utc(entity.deleted_at) if isinstance(entity.deleted_at, datetime) else None,
        "pending_email": getattr(entity, "pending_email", None),
        "pending_email_code": getattr(entity, "pending_email_code", None),
        "pending_email_code_expires_at": to_naive_utc(entity.pending_email_code_expires_at)
        if isinstance(entity.pending_email_code_expires_at, datetime)
        else None,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# UserProfile
# ═══════════════════════════════════════════════════════════════════════════════


def user_profile_from_orm(model: UserProfileModel) -> UserProfile:
    """Map a ``UserProfileModel`` row to a ``UserProfile`` domain entity."""
    prefs = dict(model.preferences or {})
    return UserProfile(
        tenant_id=mk_tenant_id(model.tenant_id),
        user_id=mk_user_id(model.user_id),
        bio=model.bio,
        preferred_style=prefs.get("preferred_style", "عادي"),
        favorite_genre=prefs.get("favorite_genre"),
        preferences=prefs,
        created_at=ensure_utc(model.created_at) if model.created_at else utc_now(),
        username=prefs.get("username"),
        full_name=prefs.get("full_name"),
    )


def user_profile_to_orm(entity: UserProfile) -> dict:
    """Convert a ``UserProfile`` domain entity to ORM column values."""
    prefs = dict(entity.preferences or {})
    prefs["preferred_style"] = entity.preferred_style
    prefs["favorite_genre"] = entity.favorite_genre
    if entity.username:
        prefs["username"] = entity.username
    if entity.full_name:
        prefs["full_name"] = entity.full_name

    return {
        "user_id": str(entity.user_id),
        "tenant_id": str(entity.tenant_id),
        "bio": entity.bio,
        "preferences": prefs,
        "created_at": to_naive_utc(entity.created_at) if isinstance(entity.created_at, datetime) else utc_now(),
    }


# ═══════════════════════════════════════════════════════════════════════════════
# UserIdentity
# ═══════════════════════════════════════════════════════════════════════════════


def user_identity_from_orm(model: UserIdentityModel) -> UserIdentity:
    """Map a ``UserIdentityModel`` row to a ``UserIdentity`` domain entity."""
    return UserIdentity(
        tenant_id=mk_tenant_id(model.tenant_id),
        id=mk_identity_id(model.id),
        user_id=mk_user_id(model.user_id),
        provider=model.provider,
        provider_identity=str(model.provider_identity),
        created_at=ensure_utc(model.created_at) if model.created_at else utc_now(),
        updated_at=ensure_utc(model.created_at) if model.created_at else utc_now(),
    )


def user_identity_to_orm(entity: UserIdentity) -> dict:
    """Convert a ``UserIdentity`` domain entity to ORM column values."""
    return {
        "id": str(entity.id),
        "tenant_id": str(entity.tenant_id),
        "user_id": str(entity.user_id),
        "provider": entity.provider,
        "provider_identity": entity.provider_identity,
        "created_at": to_naive_utc(entity.created_at) if isinstance(entity.created_at, datetime) else utc_now(),
    }


# ═══════════════════════════════════════════════════════════════════════════════
# UserSession
# ═══════════════════════════════════════════════════════════════════════════════


def user_session_from_orm(model: UserSessionModel) -> UserSession:
    """Map a ``UserSessionModel`` row to a ``UserSession`` domain entity."""
    return UserSession(
        tenant_id=mk_tenant_id(model.tenant_id),
        id=mk_session_id(model.id),
        user_id=mk_user_id(model.user_id),
        refresh_token_hash=model.refresh_token_hash,
        issued_at=ensure_utc(model.issued_at) if model.issued_at else utc_now(),
        expires_at=ensure_utc(model.expires_at) if model.expires_at else utc_now(),
        revoked_at=ensure_utc(model.revoked_at) if model.revoked_at else None,
        ip_address=model.ip_address,
        user_agent=model.user_agent,
    )


def user_session_to_orm(entity: UserSession) -> dict:
    """Convert a ``UserSession`` domain entity to ORM column values."""
    return {
        "id": str(entity.id),
        "tenant_id": str(entity.tenant_id),
        "user_id": str(entity.user_id),
        "refresh_token_hash": entity.refresh_token_hash,
        "issued_at": to_naive_utc(entity.issued_at) if isinstance(entity.issued_at, datetime) else utc_now(),
        "expires_at": to_naive_utc(entity.expires_at) if isinstance(entity.expires_at, datetime) else utc_now(),
        "revoked_at": to_naive_utc(entity.revoked_at) if isinstance(entity.revoked_at, datetime) else None,
        "ip_address": entity.ip_address,
        "user_agent": entity.user_agent,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# LoginEvent
# ═══════════════════════════════════════════════════════════════════════════════


def login_event_from_orm(model: LoginEventModel) -> LoginEvent:
    """Map a ``LoginEventModel`` row to a ``LoginEvent`` domain entity."""
    user_id: UserId | None
    user_id = mk_user_id(model.user_id) if model.user_id else None

    return LoginEvent(
        tenant_id=mk_tenant_id(model.tenant_id),
        id=mk_login_event_id(model.id),
        user_id=user_id,
        provider=model.provider,
        success=model.success,
        failure_reason=model.failure_reason,
        ip_address=model.ip_address,
        attempted_at=ensure_utc(model.attempted_at) if model.attempted_at else utc_now(),
    )


def login_event_to_orm(entity: LoginEvent) -> dict:
    """Convert a ``LoginEvent`` domain entity to ORM column values."""
    return {
        "id": str(entity.id),
        "tenant_id": str(entity.tenant_id),
        "user_id": str(entity.user_id) if entity.user_id else None,
        "provider": entity.provider,
        "success": entity.success,
        "failure_reason": entity.failure_reason,
        "ip_address": entity.ip_address,
        "attempted_at": to_naive_utc(entity.attempted_at) if isinstance(entity.attempted_at, datetime) else utc_now(),
    }


# ═══════════════════════════════════════════════════════════════════════════════
# Role
# ═══════════════════════════════════════════════════════════════════════════════


def role_from_orm(model: RoleModel) -> Role:
    """Map a ``RoleModel`` row to a ``Role`` domain entity."""
    permissions = frozenset(Permission(p.code) for p in (model.permissions or []) if p.code)
    return Role(
        tenant_id=mk_tenant_id(model.tenant_id),
        id=mk_role_id(model.id),
        name=model.name,
        slug=model.slug,
        description=model.description or "",
        permissions=permissions,
        is_system_role=model.is_system_role or False,
        created_at=ensure_utc(model.created_at) if model.created_at else utc_now(),
        updated_at=ensure_utc(model.updated_at) if model.updated_at else utc_now(),
    )


def role_to_orm(entity: Role) -> dict:
    """Convert a ``Role`` domain entity to ORM column values."""
    return {
        "id": int(entity.id),
        "tenant_id": str(entity.tenant_id),
        "name": entity.name,
        "slug": entity.slug,
        "description": entity.description or "",
        "is_system_role": entity.is_system_role,
        "created_at": to_naive_utc(entity.created_at) if isinstance(entity.created_at, datetime) else utc_now(),
        "updated_at": to_naive_utc(utc_now()),
    }


# ═══════════════════════════════════════════════════════════════════════════════
# Tenant
# ═══════════════════════════════════════════════════════════════════════════════


def tenant_from_orm(model: TenantModel) -> Tenant:
    """Map a ``TenantModel`` row to a ``Tenant`` domain entity."""
    tier = _parse_tenant_tier(model.tier)
    status = _parse_tenant_status(model.status)
    return Tenant(
        id=mk_tenant_id(model.id),
        name=model.name,
        slug=model.slug,
        tier=tier,
        status=status,
        settings=model.settings or {},
        created_at=ensure_utc(model.created_at) if model.created_at else utc_now(),
        updated_at=ensure_utc(model.updated_at) if model.updated_at else utc_now(),
    )


def tenant_to_orm(entity: Tenant) -> dict:
    """Convert a ``Tenant`` domain entity to ORM column values."""
    return {
        "id": str(entity.id),
        "name": entity.name,
        "slug": entity.slug,
        "tier": entity.tier.name.lower() if entity.tier else "free",
        "status": entity.status.name.lower() if entity.status else "active",
        "settings": entity.settings,
        "created_at": to_naive_utc(entity.created_at) if isinstance(entity.created_at, datetime) else utc_now(),
        "updated_at": to_naive_utc(utc_now()),
    }


def _parse_tenant_tier(raw: str) -> TenantTier:
    try:
        return TenantTier[raw.upper()]
    except (KeyError, AttributeError):
        return TenantTier.FREE


def _parse_tenant_status(raw: str) -> TenantStatus:
    try:
        return TenantStatus[raw.upper()]
    except (KeyError, AttributeError):
        return TenantStatus.ACTIVE
