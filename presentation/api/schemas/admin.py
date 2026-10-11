"""Admin-related Pydantic boundary models."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class AuditEventOut(BaseModel):
    """Lightweight view of a single audit event."""

    id: str
    action: str
    actor_id: str | None = None
    timestamp: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    hmac_signature: str | None = None

    @classmethod
    def from_entity(cls, ev: object) -> AuditEventOut:
        """Build an AuditEventOut from an audit event entity."""
        ts = getattr(ev, "timestamp", None)
        actor = getattr(ev, "actor_id", None)
        return cls(
            id=str(getattr(ev, "id", "")),
            action=str(getattr(ev, "action", "")),
            actor_id=str(actor) if actor is not None else None,
            timestamp=ts.isoformat() if ts is not None and hasattr(ts, "isoformat") else None,
            metadata=dict(getattr(ev, "metadata", {}) or {}),
            hmac_signature=getattr(ev, "hmac_signature", None),
        )


class StatsOut(BaseModel):
    """Admin dashboard snapshot (mirrors SystemStatsDTO)."""

    total_users: int
    total_books: int
    banned_users: int | None = None
    active_requests: int | None = None
    pending_requests: int | None = None
    total_active_admins: int | None = None
    active_user_count: int | None = None
    is_partial: bool = False
    snapshot_at: str | None = None
    warnings: list[str] = Field(default_factory=list)
    recent_audit_events: list[AuditEventOut] = Field(default_factory=list)
    total_reviews: int = 0
    books_by_category: dict[str, int] = Field(default_factory=dict)
    requests_by_status: dict[str, int] = Field(default_factory=dict)
    new_users_today: int = 0
    books_added_today: int = 0

    @classmethod
    def from_dto(cls, dto: object) -> StatsOut:
        """Build a StatsOut from a SystemStatsDTO."""
        snap = getattr(dto, "snapshot_at", None)
        events = getattr(dto, "recent_audit_events", None) or []
        return cls(
            total_users=dto.total_users,  # type: ignore[attr-defined]
            total_books=dto.total_books,  # type: ignore[attr-defined]
            banned_users=getattr(dto, "banned_users", None),
            active_requests=getattr(dto, "active_requests", None),
            pending_requests=getattr(dto, "pending_requests", None),
            total_active_admins=getattr(dto, "total_active_admins", None),
            active_user_count=getattr(dto, "active_user_count", None),
            is_partial=bool(getattr(dto, "is_partial", False)),
            snapshot_at=snap.isoformat() if snap is not None and hasattr(snap, "isoformat") else None,
            warnings=list(getattr(dto, "warnings", []) or []),
            recent_audit_events=[AuditEventOut.from_entity(e) for e in events],
            total_reviews=getattr(dto, "total_reviews", 0),
            books_by_category=getattr(dto, "books_by_category", {}),
            requests_by_status=getattr(dto, "requests_by_status", {}),
            new_users_today=getattr(dto, "new_users_today", 0),
            books_added_today=getattr(dto, "books_added_today", 0),
        )


class AdminUserOut(BaseModel):
    """Admin view of a single user."""

    id: str
    name: str = ""
    email: str = ""
    is_active: bool = True
    is_admin: bool = False
    created_at: str | None = None
    books_count: int = 0


class AdminUsersListOut(BaseModel):
    """Paginated admin user list."""

    users: list[AdminUserOut]
    total: int


class AdminRequestOut(BaseModel):
    """Admin view of a book request."""

    id: str
    title: str = ""
    author: str = ""
    user_name: str = ""
    status: str
    created_at: str | None = None

    @classmethod
    def from_entity(cls, req: object) -> AdminRequestOut:
        ts = getattr(req, "requested_at", None) or getattr(req, "created_at", None)
        user = getattr(req, "user", None)
        user_name = getattr(user, "display_name", "") or getattr(user, "email", "") if user else ""
        if not user_name:
            user_name = str(getattr(req, "user_id", ""))
        return cls(
            id=str(getattr(req, "id", "")),
            title=str(getattr(req, "title", "")),
            author=str(getattr(req, "author", "")),
            user_name=user_name,
            status=str(getattr(req, "status", "")),
            created_at=ts.isoformat() if ts is not None and hasattr(ts, "isoformat") else None,
        )


class AdminRequestsListOut(BaseModel):
    """Paginated admin request list."""

    requests: list[AdminRequestOut]
    total: int


class AdminRequestUpdateIn(BaseModel):
    """Body for PUT /admin/requests/{id}."""

    status: str


# ── Admin user management (RBAC super_admin role) ──────────────────────────────


class AdminUserItemOut(BaseModel):
    """Single admin user in the admin-users list."""

    user_id: str
    email: str | None = None
    name: str | None = None
    granted_at: str | None = None
    granted_by: str | None = None
    granted_by_name: str | None = None


class AdminUsersListOut2(BaseModel):
    """List of admin users."""

    users: list[AdminUserItemOut]
    total: int


class AdminGrantIn(BaseModel):
    """Body for POST /admin/admin-users/grant."""

    user_id: str


class AdminRevokeIn(BaseModel):
    """Body for POST /admin/admin-users/revoke."""

    user_id: str


# ── Response models for dict-returning endpoints ───────────────────────────────


class AuditLogOut(BaseModel):
    """Structured response for GET /admin/audit-log."""

    events: list[AuditEventOut] = Field(default_factory=list)
    total: int = 0


class StatusOut(BaseModel):
    """Generic status response for toggle/ grant/ revoke endpoints."""

    user_id: str
    status: str


class StatusMessageOut(BaseModel):
    """Simple status + message response for retry/ delete endpoints."""

    status: str
    message: str
