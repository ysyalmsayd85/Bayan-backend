"""presentation/api/routers/admin_router.py.

──────────────────────────────────────────────────────────────────────────────
HTTP router for admin / operational resources.

All endpoints are protected by ``require_admin_any`` (router-level).
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, Query, Request

from application.admin.get_system_stats_use_case import GetSystemStatsUseCase
from application.admin.manage_admin_users_use_case import AdminUserManagementUseCase
from application.ports.repositories.admin_repo import AdminRepo
from application.ports.repositories.audit_repo import AuditRepo
from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.book_request_repo import BookRequestRepo
from application.ports.repositories.role_repo import RoleRepo
from application.ports.repositories.user_repo import UserRepo
from application.use_cases.auth.assign_role_use_case import AssignRoleInput, AssignRoleUseCase
from application.use_cases.auth.revoke_role_use_case import RevokeRoleInput, RevokeRoleUseCase
from domain.entities.book_request import RequestStatus
from domain.entities.user import User
from domain.value_objects.user_status import UserStatus
from presentation.api.admin_rate_limiter import check_admin_rate_limit
from presentation.api.auth import require_admin_permission
from presentation.api.auth_deps import get_current_user
from presentation.api.auth_rate_limiter import check_auth_rate_limit
from presentation.api.dependencies import (
    get_container,
    http_error,
    resolve_dep,
)
from presentation.api.schemas import (
    AdminGrantIn,
    AdminRequestOut,
    AdminRequestsListOut,
    AdminRequestUpdateIn,
    AdminRevokeIn,
    AdminUserItemOut,
    AdminUserOut,
    AdminUsersListOut,
    AdminUsersListOut2,
    AuditEventOut,
    AuditLogOut,
    StatsOut,
    StatusOut,
)
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Ok

logger = logging.getLogger("bayan.api.admin")

router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[
        Depends(check_admin_rate_limit),
    ],
)


# ── Local dependencies ────────────────────────────────────────────────────────


def get_stats_use_case(container: object = Depends(get_container)) -> GetSystemStatsUseCase:
    return resolve_dep(container, GetSystemStatsUseCase, "GetSystemStatsUseCase")


def get_audit_repo(container: object = Depends(get_container)) -> AuditRepo:
    return resolve_dep(container, AuditRepo, "AuditRepo")  # type: ignore[type-abstract]


def get_user_repo(container: object = Depends(get_container)) -> UserRepo:
    return resolve_dep(container, UserRepo, "UserRepo")  # type: ignore[type-abstract]


def get_book_repo(container: object = Depends(get_container)) -> BookRepo:
    return resolve_dep(container, BookRepo, "BookRepo")  # type: ignore[type-abstract]


def get_book_request_repo(container: object = Depends(get_container)) -> BookRequestRepo:
    return resolve_dep(container, BookRequestRepo, "BookRequestRepo")  # type: ignore[type-abstract]


def get_role_repo(container: object = Depends(get_container)) -> RoleRepo:
    return resolve_dep(container, RoleRepo, "RoleRepo")  # type: ignore[type-abstract]


def get_assign_role_uc(container: object = Depends(get_container)) -> AssignRoleUseCase:
    return resolve_dep(container, AssignRoleUseCase, "AssignRoleUseCase")


def get_revoke_role_uc(container: object = Depends(get_container)) -> RevokeRoleUseCase:
    return resolve_dep(container, RevokeRoleUseCase, "RevokeRoleUseCase")


def get_admin_repo(container: object = Depends(get_container)) -> AdminRepo:
    return resolve_dep(container, AdminRepo, "AdminRepo")  # type: ignore[type-abstract]


def get_admin_user_mgmt_uc(
    container: object = Depends(get_container),
) -> AdminUserManagementUseCase:
    return resolve_dep(
        container,
        AdminUserManagementUseCase,
        "AdminUserManagementUseCase",
    )


# ── Stats ─────────────────────────────────────────────────────────────────────


@router.get("/stats", response_model=StatsOut)
async def system_stats(
    _admin: None = Depends(require_admin_permission("admin.stats")),
    stats_uc: GetSystemStatsUseCase = Depends(get_stats_use_case),
) -> StatsOut:
    """Return a snapshot of key platform metrics for the admin dashboard."""
    result = await stats_uc()
    if result.is_err():
        raise http_error(result.unwrap_err())
    return StatsOut.from_dto(result.unwrap())


# ── Audit log ─────────────────────────────────────────────────────────────────


@router.get("/audit-log", response_model=AuditLogOut)
async def audit_log(
    limit: int = 100,
    _admin: None = Depends(require_admin_permission("admin.audit", "admin.users")),
    audit_repo: AuditRepo = Depends(get_audit_repo),
) -> AuditLogOut:
    """Return recent audit log entries (newest-first, max 1000)."""
    result = await audit_repo.get_recent_events(limit=min(limit, 1000))
    if result.is_err():
        raise http_error(result.unwrap_err())
    events = [AuditEventOut.from_entity(e) for e in result.unwrap()]
    return AuditLogOut(events=events, total=len(events))


# ── User management ───────────────────────────────────────────────────────────

_ADMIN_ROLE_SLUG = "admin"


@router.get("/users", response_model=AdminUsersListOut)
async def admin_list_users(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _admin: None = Depends(require_admin_permission("admin.users", "user.manage")),
    user_repo: UserRepo = Depends(get_user_repo),
    admin_repo: AdminRepo = Depends(get_admin_repo),
    role_repo: RoleRepo = Depends(get_role_repo),
) -> AdminUsersListOut:
    """Return a paginated list of all users with admin status."""
    result = await user_repo.list_users(page=page, page_size=page_size)
    if result.is_err():
        raise http_error(result.unwrap_err())
    users, total = result.unwrap()

    admin_ids: set[str] = set()
    admins_result = await admin_repo.get_all_active()
    if isinstance(admins_result, Ok):
        admin_ids = {str(a.user_id) for a in admins_result.unwrap()}

    items: list[AdminUserOut] = []
    for u in users:
        items.append(
            AdminUserOut(
                id=str(u.id),
                name=getattr(u, "display_name", "") or getattr(u.profile, "full_name", "")
                if hasattr(u, "profile")
                else "",
                email=getattr(u, "email", ""),
                is_active=u.status not in (UserStatus.BANNED, UserStatus.PENDING_DELETION)
                if hasattr(u, "status")
                else True,
                is_admin=str(u.id) in admin_ids,
                created_at=u.created_at.isoformat() if hasattr(u, "created_at") and u.created_at is not None else None,
                books_count=0,
            )
        )
    return AdminUsersListOut(users=items, total=total)


@router.post("/users/{user_id}/toggle-status", response_model=StatusOut)
async def admin_toggle_user_status(
    user_id: str,
    request: Request,
    _admin: None = Depends(require_admin_permission("admin.users", "user.manage")),
    user_repo: UserRepo = Depends(get_user_repo),
) -> StatusOut:
    """Toggle a user between active and banned status."""
    await check_auth_rate_limit(request, "admin-action")
    uid = UserId(user_id)
    user_result = await user_repo.get_by_id(uid)
    if user_result.is_err():
        raise http_error(user_result.unwrap_err())
    user: User = user_result.unwrap()

    if user.status == UserStatus.BANNED:
        muted_user = user.unban()
        action = "unbanned"
    else:
        muted_user = user.ban()
        action = "banned"

    save_result = await user_repo.save(muted_user)
    if save_result.is_err():
        raise http_error(save_result.unwrap_err())

    return StatusOut(user_id=user_id, status=action)


@router.post("/users/{user_id}/toggle-admin", response_model=StatusOut)
async def admin_toggle_user_admin(
    user_id: str,
    request: Request,
    current_user: UserId = Depends(get_current_user),
    _admin: None = Depends(require_admin_permission("role.manage", "admin.users")),
    assign_role_uc: AssignRoleUseCase = Depends(get_assign_role_uc),
    revoke_role_uc: RevokeRoleUseCase = Depends(get_revoke_role_uc),
    role_repo: RoleRepo = Depends(get_role_repo),
    admin_repo: AdminRepo = Depends(get_admin_repo),
) -> StatusOut:
    """Toggle a user's admin status (grant or revoke admin role).

    Only a super_admin may perform this action.
    """
    await check_auth_rate_limit(request, "admin-action")
    uid = UserId(user_id)

    actor_roles_result = await role_repo.get_user_role_slugs(current_user)
    if actor_roles_result.is_err():
        raise http_error(actor_roles_result.unwrap_err())
    if "super_admin" not in actor_roles_result.unwrap():
        raise http_error(AppError.FORBIDDEN)

    admin_result = await admin_repo.get_by_id(uid)
    is_currently_admin = isinstance(admin_result, Ok) and admin_result.unwrap().is_active

    role_result = await role_repo.get_by_slug(_ADMIN_ROLE_SLUG)
    if role_result.is_err():
        raise http_error(role_result.unwrap_err())
    role = role_result.unwrap()
    role_id = role.id

    result: Any
    if is_currently_admin:
        result = await revoke_role_uc(RevokeRoleInput(user_id=uid, role_id=role_id))
        action = "revoked"
    else:
        result = await assign_role_uc(AssignRoleInput(user_id=uid, role_id=role_id))
        action = "granted"

    if result.is_err():
        raise http_error(result.unwrap_err())

    return StatusOut(user_id=user_id, status=action)


# ── Admin user management (RBAC super_admin role) ──────────────────────────────


@router.get("/admin-users", response_model=AdminUsersListOut2)
async def admin_list_admin_users(
    _admin: None = Depends(require_admin_permission("admin.users", "role.manage")),
    admin_user_mgmt_uc: AdminUserManagementUseCase = Depends(get_admin_user_mgmt_uc),
) -> AdminUsersListOut2:
    """Return all users with the super_admin role (from user_roles RBAC table)."""
    result = await admin_user_mgmt_uc.list_admin_users()
    if result.is_err():
        raise http_error(result.unwrap_err())
    items = result.unwrap()
    return AdminUsersListOut2(
        users=[
            AdminUserItemOut(
                user_id=str(u.user_id),
                email=u.email,
                name=u.name,
                granted_at=u.granted_at,
                granted_by=str(u.granted_by) if u.granted_by is not None else None,
                granted_by_name=u.granted_by_name,
            )
            for u in items
        ],
        total=len(items),
    )


@router.post("/admin-users/grant", response_model=StatusOut)
async def admin_grant_admin_user(
    body: AdminGrantIn,
    current_user: UserId = Depends(get_current_user),
    _admin: None = Depends(require_admin_permission("role.manage", "admin.users")),
    admin_user_mgmt_uc: AdminUserManagementUseCase = Depends(get_admin_user_mgmt_uc),
) -> StatusOut:
    """Grant the super_admin role to a user by user_id."""
    uid = UserId(body.user_id)
    result = await admin_user_mgmt_uc.grant_admin(
        actor_id=current_user,
        target_user_id=uid,
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    return StatusOut(user_id=body.user_id, status="granted")


@router.post("/admin-users/revoke", response_model=StatusOut)
async def admin_revoke_admin_user(
    body: AdminRevokeIn,
    current_user: UserId = Depends(get_current_user),
    _admin: None = Depends(require_admin_permission("role.manage", "admin.users")),
    admin_user_mgmt_uc: AdminUserManagementUseCase = Depends(get_admin_user_mgmt_uc),
) -> StatusOut:
    """Revoke the super_admin role from a user by user_id."""
    uid = UserId(body.user_id)
    result = await admin_user_mgmt_uc.revoke_admin(
        actor_id=current_user,
        target_user_id=uid,
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    return StatusOut(user_id=body.user_id, status="revoked")


# ── Request management ────────────────────────────────────────────────────────


@router.get("/requests", response_model=AdminRequestsListOut)
async def admin_list_requests(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: str | None = Query(default=None),
    _admin: None = Depends(require_admin_permission("admin.requests", "book.fulfill")),
    request_repo: BookRequestRepo = Depends(get_book_request_repo),
) -> AdminRequestsListOut:
    """Return a paginated list of all book requests (admin view)."""
    req_status: RequestStatus | None = None
    if status is not None:
        try:
            req_status = RequestStatus(status)
        except ValueError:
            raise http_error(AppError.INVALID_INPUT, detail=f"Invalid status: {status}")

    result = await request_repo.list_all(page=page, page_size=page_size, status=req_status)
    if result.is_err():
        raise http_error(result.unwrap_err())
    requests_list, total = result.unwrap()

    items = [AdminRequestOut.from_entity(r) for r in requests_list]
    return AdminRequestsListOut(requests=items, total=total)


@router.put("/requests/{request_id}", response_model=AdminRequestOut)
async def admin_update_request_status(
    request_id: str,
    body: AdminRequestUpdateIn,
    _admin: None = Depends(require_admin_permission("admin.requests", "book.fulfill")),
    request_repo: BookRequestRepo = Depends(get_book_request_repo),
) -> AdminRequestOut:
    """Update the status of a book request."""
    from shared.ids import RequestId

    rid = RequestId(request_id)
    req_result = await request_repo.get_by_id(rid)
    if req_result.is_err():
        raise http_error(req_result.unwrap_err())
    req = req_result.unwrap()

    try:
        new_status = RequestStatus(body.status)
    except ValueError:
        raise http_error(AppError.INVALID_INPUT, detail=f"Invalid status: {body.status}")

    if not req.status.is_legal_transition(new_status):
        raise http_error(
            AppError.INVALID_INPUT,
            detail=f"Cannot transition from {req.status.value} to {new_status.value}",
        )

    updated = req.with_status(new_status)
    save_result = await request_repo.save(updated)
    if save_result.is_err():
        raise http_error(save_result.unwrap_err())

    return AdminRequestOut.from_entity(updated)
