"""SQLAlchemy adapter for AdminRepo port.

SAAS TRANSFORMATION — Phase 1, S8
─────────────────────────────────
Replaces ``PostgresAdminRepo``.  Uses ORM models from ``orm_models``
for CRUD operations against the ``admins`` table.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from application.ports.repositories.admin_repo import AdminRepo
from domain.entities.admin import Admin, AdminRole
from domain.value_objects.permissions import Permission
from infrastructure.database.orm_models import AdminsModel
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext
from shared.time_utils import ensure_utc, utc_now

logger = logging.getLogger(__name__)


def _permissions_to_jsonb(permissions: frozenset[Permission]) -> dict[str, bool]:
    return {p.value: True for p in permissions}


def _jsonb_to_permissions(raw: Any) -> frozenset[Permission]:
    if raw is None:
        return frozenset()
    if isinstance(raw, str):
        raw = json.loads(raw)
    return Permission.from_dict({str(k): v for k, v in raw.items()})


def _model_to_admin(model: AdminsModel) -> Admin:
    try:
        role = AdminRole(model.role)
    except ValueError:
        logger.warning("Unknown admin role %r — defaulting to SUB_ADMIN", model.role)
        role = AdminRole.SUB_ADMIN

    permissions = _jsonb_to_permissions(model.permissions)
    added_by = UserId(str(model.added_by)) if model.added_by is not None else None
    added_at = ensure_utc(model.added_at) if model.added_at is not None else utc_now()

    return Admin(
        tenant_id=model.tenant_id,
        user_id=UserId(str(model.user_id)),
        username=model.username,
        full_name=model.full_name,
        role=role,
        permissions=permissions,
        added_by=added_by,
        added_at=added_at,
        is_active=bool(model.is_active),
    )


class SqlalchemyAdminRepo(AdminRepo):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def get_by_id(self, user_id: UserId) -> Result[Admin, AppError]:
        tenant_id = TenantContext.get()
        uid = int(user_id)
        try:
            async with self._session_factory() as session:
                stmt = select(AdminsModel).where(AdminsModel.user_id == uid)
                if tenant_id is not None:
                    stmt = stmt.where(AdminsModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
            if model is None:
                return Err(AppError.NOT_FOUND)
            return Ok(_model_to_admin(model))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[AdminRepo.get_by_id] uid=%d: %s", uid, exc, exc_info=True)
            return Err(AppError.INTERNAL)

    async def get_all_active(self) -> Result[list[Admin], AppError]:
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                stmt = select(AdminsModel).where(AdminsModel.is_active.is_(True)).order_by(AdminsModel.added_at.asc())
                if tenant_id is not None:
                    stmt = stmt.where(AdminsModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok([_model_to_admin(m) for m in models])
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[AdminRepo.get_all_active] %s", exc, exc_info=True)
            return Err(AppError.INTERNAL)

    async def save(self, admin: Admin) -> Result[None, AppError]:
        tenant_id = TenantContext.get()
        uid = int(admin.user_id)
        added_by = int(admin.added_by) if admin.added_by is not None else None
        added_at = ensure_utc(admin.added_at) if isinstance(admin.added_at, datetime) else utc_now()
        perms_json = _permissions_to_jsonb(admin.permissions)

        try:
            async with self._session_factory() as session:
                stmt = select(AdminsModel).where(AdminsModel.user_id == uid)
                if tenant_id is not None:
                    stmt = stmt.where(AdminsModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                existing = result.scalar_one_or_none()

                if existing:
                    existing.username = admin.username
                    existing.full_name = admin.full_name
                    existing.role = admin.role.value if admin.role is not None else AdminRole.SUB_ADMIN.value
                    existing.permissions = json.dumps(perms_json)
                    existing.added_by = added_by
                    existing.is_active = admin.is_active
                else:
                    vals = {
                        "user_id": uid,
                        "username": admin.username,
                        "full_name": admin.full_name,
                        "role": admin.role.value if admin.role is not None else AdminRole.SUB_ADMIN.value,
                        "permissions": json.dumps(perms_json),
                        "added_by": added_by,
                        "added_at": added_at,
                        "is_active": admin.is_active,
                    }
                    if tenant_id is not None:
                        vals["tenant_id"] = str(tenant_id)
                    session.add(AdminsModel(**vals))
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[AdminRepo.save] uid=%d: %s", uid, exc, exc_info=True)
            return Err(AppError.INTERNAL)
