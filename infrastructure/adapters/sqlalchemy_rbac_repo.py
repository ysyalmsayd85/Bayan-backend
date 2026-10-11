"""SQLAlchemy adapter for RoleRepo port.

BAYAN AUTH MIGRATION — Phase 4, Batch 4.C
──────────────────────────────────────────
"""

from __future__ import annotations

import logging

from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import joinedload

from application.ports.repositories.role_repo import RoleRepo
from domain.entities.role import Role
from infrastructure.adapters._mappers import role_from_orm, role_to_orm
from infrastructure.database.auth_models import RoleModel, UserRoleModel
from shared.errors import AppError
from shared.ids import RoleId, UserId
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext

logger = logging.getLogger(__name__)


class SqlalchemyRoleRepo(RoleRepo):
    """SQLAlchemy-backed implementation of ``RoleRepo``."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def get_by_id(self, role_id: RoleId) -> Result[Role, AppError]:
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                stmt = select(RoleModel).options(joinedload(RoleModel.permissions)).where(RoleModel.id == int(role_id))
                if tenant_id is not None:
                    stmt = stmt.where(
                        (RoleModel.tenant_id == str(tenant_id)) | (RoleModel.is_system_role == True)  # noqa: E712
                    )
                result = await session.execute(stmt)
                model = result.unique().scalar_one_or_none()
            if model is None:
                return Err(AppError.NOT_FOUND)
            return Ok(role_from_orm(model))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[RoleRepo.get_by_id] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_by_slug(self, slug: str) -> Result[Role, AppError]:
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                stmt = select(RoleModel).options(joinedload(RoleModel.permissions)).where(RoleModel.slug == slug)
                if tenant_id is not None:
                    stmt = stmt.where(
                        (RoleModel.tenant_id == str(tenant_id)) | (RoleModel.is_system_role == True)  # noqa: E712
                    )
                result = await session.execute(stmt)
                model = result.unique().scalar_one_or_none()
            if model is None:
                return Err(AppError.NOT_FOUND)
            return Ok(role_from_orm(model))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[RoleRepo.get_by_slug] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_all(self) -> Result[list[Role], AppError]:
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                stmt = select(RoleModel).options(joinedload(RoleModel.permissions))
                if tenant_id is not None:
                    stmt = stmt.where(
                        (RoleModel.tenant_id == str(tenant_id)) | (RoleModel.is_system_role == True)  # noqa: E712
                    )
                stmt = stmt.order_by(RoleModel.id)
                result = await session.execute(stmt)
                models = result.unique().scalars().all()
            return Ok([role_from_orm(m) for m in models])
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[RoleRepo.get_all] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def save(self, role: Role) -> Result[None, AppError]:
        tenant_id = TenantContext.get()
        try:
            values = role_to_orm(role)
            if tenant_id is not None:
                values["tenant_id"] = str(tenant_id)
            async with self._session_factory() as session:
                if tenant_id is not None:
                    stmt = select(RoleModel).where(
                        RoleModel.id == int(role.id),
                        RoleModel.tenant_id == str(tenant_id),
                    )
                    result = await session.execute(stmt)
                    existing = result.scalar_one_or_none()
                else:
                    existing = await session.get(RoleModel, int(role.id))
                if existing:
                    for key, val in values.items():
                        setattr(existing, key, val)
                else:
                    session.add(RoleModel(**values))
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[RoleRepo.save] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_users_by_role_slug(
        self,
        slug: str,
    ) -> Result[list[UserId], AppError]:
        """Return all user IDs assigned a role with the given slug.

        Returns
        -------
        ``Ok(list[UserId])``
        ``Err(AppError.NOT_FOUND)`` — no role exists with this slug.
        ``Err(AppError.UNAVAILABLE)`` — transient storage failure.
        """
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(UserRoleModel.user_id)
                    .join(RoleModel, UserRoleModel.role_id == RoleModel.id)
                    .where(RoleModel.slug == slug)
                )
                tenant_id = TenantContext.get()
                if tenant_id is not None:
                    stmt = stmt.where(
                        (RoleModel.tenant_id == str(tenant_id)) | (RoleModel.is_system_role == True)  # noqa: E712
                    )
                result = await session.execute(stmt)
                rows = result.all()
            if not rows:
                return Ok([])
            return Ok([UserId(row[0]) for row in rows])
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[RoleRepo.get_users_by_role_slug] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    # ── RBAC-specific helpers (beyond RoleRepo port) ───────────────────────

    async def get_user_role_slugs(self, user_id: UserId) -> Result[list[str], AppError]:
        """Return all role slugs assigned to a user."""
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(RoleModel.slug)
                    .join(UserRoleModel, UserRoleModel.role_id == RoleModel.id)
                    .where(UserRoleModel.user_id == str(user_id))
                )
                tenant_id = TenantContext.get()
                if tenant_id is not None:
                    stmt = stmt.where(
                        (RoleModel.tenant_id == str(tenant_id)) | (RoleModel.is_system_role == True)  # noqa: E712
                    )
                result = await session.execute(stmt)
                slugs = [row[0] for row in result.all()]
            return Ok(slugs)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[RoleRepo.get_user_role_slugs] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_user_permissions(
        self,
        user_id: UserId,
    ) -> Result[list[str], AppError]:
        """Return all permission codes granted to a user via their roles.

        System roles (``is_system_role=True``) are tenant-agnostic: they are
        visible to users regardless of which tenant the JWT was issued under.
        This allows a super_admin elevated in the default tenant to have full
        permissions when logged in under their own tenant.
        """
        try:
            tenant_id = TenantContext.get()
            async with self._session_factory() as session:
                if tenant_id is not None:
                    raw_sql = text(
                        "SELECT DISTINCT p.code "
                        "FROM permissions p "
                        "JOIN role_permissions rp ON rp.permission_id = p.id "
                        "JOIN user_roles ur ON ur.role_id = rp.role_id "
                        "JOIN roles r ON r.id = rp.role_id "
                        "WHERE ur.user_id = :user_id "
                        "AND (r.tenant_id = :tenant_id OR r.is_system_role = TRUE) "
                        "ORDER BY p.code"
                    )
                    params: dict[str, object] = {
                        "user_id": str(user_id),
                        "tenant_id": str(tenant_id),
                    }
                else:
                    raw_sql = text(
                        "SELECT DISTINCT p.code "
                        "FROM permissions p "
                        "JOIN role_permissions rp ON rp.permission_id = p.id "
                        "JOIN user_roles ur ON ur.role_id = rp.role_id "
                        "JOIN roles r ON r.id = rp.role_id "
                        "WHERE ur.user_id = :user_id "
                        "ORDER BY p.code"
                    )
                    params = {"user_id": str(user_id)}
                result = await session.execute(raw_sql, params)
                codes = [row[0] for row in result.all()]
            return Ok(codes)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[RoleRepo.get_user_permissions] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def seed_role_permissions(
        self,
        role_id: RoleId,
        permission_codes: list[str],
    ) -> Result[None, AppError]:
        """Ensure permission codes exist and link them to the role (idempotent).

        Permissions are created under the system tenant (server-default) and
        resolved tenant-aware: a role is linked to a permission owned by its own
        tenant when one exists, falling back to the shared system permission of
        the same code.
        """
        if not permission_codes:
            return Ok(None)
        try:
            tenant_id = TenantContext.get()
            system_tenant = "00000000000000000000000000000000"
            link_tenant = str(tenant_id) if tenant_id is not None else system_tenant
            async with self._session_factory() as session:
                for code in permission_codes:
                    await session.execute(
                        text(
                            "INSERT INTO permissions (code, description) "
                            "VALUES (:code, :desc) "
                            "ON CONFLICT (tenant_id, code) DO NOTHING"
                        ),
                        {"code": code, "desc": f"RBAC permission: {code}"},
                    )
                await session.flush()

                permission_ids: set[int] = set()
                for code in permission_codes:
                    if tenant_id is not None:
                        perm_id = (
                            await session.execute(
                                text(
                                    "SELECT id FROM permissions "
                                    "WHERE code = :code "
                                    "AND (tenant_id = :tenant_id OR tenant_id = :system_tenant) "
                                    "ORDER BY CASE WHEN tenant_id = :tenant_id THEN 0 ELSE 1 END "
                                    "LIMIT 1"
                                ),
                                {
                                    "code": code,
                                    "tenant_id": str(tenant_id),
                                    "system_tenant": system_tenant,
                                },
                            )
                        ).scalar()
                    else:
                        perm_id = (
                            await session.execute(
                                text("SELECT id FROM permissions WHERE code = :code LIMIT 1"),
                                {"code": code},
                            )
                        ).scalar_one_or_none()
                    if perm_id is not None:
                        permission_ids.add(int(perm_id))

                for perm_id in permission_ids:
                    await session.execute(
                        text(
                            "INSERT INTO role_permissions (role_id, permission_id, tenant_id) "
                            "VALUES (:role_id, :perm_id, :tenant_id) ON CONFLICT DO NOTHING"
                        ),
                        {"role_id": int(role_id), "perm_id": perm_id, "tenant_id": link_tenant},
                    )
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[RoleRepo.seed_role_permissions] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def assign_role_to_user(
        self,
        user_id: UserId,
        role_id: RoleId,
    ) -> Result[None, AppError]:
        """Assign a role to a user (idempotent).

        System roles (``is_system_role=True``) are assignable regardless of
        the current tenant context — they live globally.
        """
        try:
            async with self._session_factory() as session:
                from sqlalchemy import text

                tenant_id = TenantContext.get()
                if tenant_id is not None:
                    stmt = text(
                        "INSERT INTO user_roles (user_id, role_id, tenant_id) "
                        "SELECT :user_id, CAST(:role_id AS integer), CAST(:tenant_id AS varchar) "
                        "WHERE EXISTS("
                        "  SELECT 1 FROM roles "
                        "  WHERE id = CAST(:role_id AS integer) "
                        "  AND (tenant_id = CAST(:tenant_id AS varchar) OR is_system_role = TRUE)"
                        ") "
                        "ON CONFLICT DO NOTHING"
                    )
                    params: dict[str, object] = {
                        "user_id": str(user_id),
                        "role_id": int(role_id),
                        "tenant_id": str(tenant_id),
                    }
                else:
                    stmt = text(
                        "INSERT INTO user_roles (user_id, role_id) VALUES (:user_id, :role_id) ON CONFLICT DO NOTHING"
                    )
                    params = {"user_id": str(user_id), "role_id": int(role_id)}
                await session.execute(stmt, params)
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[RoleRepo.assign_role_to_user] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def revoke_role_from_user(
        self,
        user_id: UserId,
        role_id: RoleId,
    ) -> Result[None, AppError]:
        """Remove a role from a user."""
        try:
            async with self._session_factory() as session:
                from sqlalchemy import text

                tenant_id = TenantContext.get()
                if tenant_id is not None:
                    stmt = text(
                        "DELETE FROM user_roles "
                        "WHERE user_id = CAST(:user_id AS varchar) "
                        "AND role_id = CAST(:role_id AS integer) "
                        "AND role_id IN ("
                        "  SELECT id FROM roles "
                        "  WHERE (tenant_id = CAST(:tenant_id AS varchar) OR is_system_role = TRUE)"
                        ")"
                    )
                    params: dict[str, object] = {
                        "user_id": str(user_id),
                        "role_id": int(role_id),
                        "tenant_id": str(tenant_id),
                    }
                else:
                    stmt = text("DELETE FROM user_roles WHERE user_id = :user_id AND role_id = :role_id")
                    params = {"user_id": str(user_id), "role_id": int(role_id)}
                await session.execute(stmt, params)
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[RoleRepo.revoke_role_from_user] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)
