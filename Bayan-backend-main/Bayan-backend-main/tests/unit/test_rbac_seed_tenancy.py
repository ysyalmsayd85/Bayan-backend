"""Phase 1.2 — RBAC seed/upsert must be tenant-scoped (R2).

Proves against a schema mirroring the migrated Postgres shape:
- ``permissions`` unique on ``(tenant_id, code)`` (migration 0051)
- ``roles`` unique on ``(tenant_id, slug)`` (migration 0046 / F-13)
- ``tenant_id`` columns carry the all-zero system-tenant server default

The seed's raw ``INSERT ... ON CONFLICT (code)`` used to reference a
global-unique constraint that no longer exists after 0051, which failed on
every fresh boot.  These tests assert the upserts target
``(tenant_id, code)`` instead and stay idempotent.
"""

from __future__ import annotations

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from application.ports.repositories.role_repo import RoleRepo
from infrastructure.adapters.sqlalchemy_rbac_repo import SqlalchemyRoleRepo
from infrastructure.database.seed_rbac import (
    PERMISSION_DEFINITIONS,
    ROLE_DEFINITIONS,
    seed_rbac,
)
from shared.ids import RoleId
from shared.result import Ok
from shared.tenant_context import TenantContext

DEFAULT_TENANT = "00000000000000000000000000000000"
TENANT_A = "tenant-a"
TENANT_B = "tenant-b"

_DDL_STATEMENTS: list[str] = [
    "CREATE TABLE tenants ("
    "  id VARCHAR(36) PRIMARY KEY,"
    "  name VARCHAR(255) NOT NULL DEFAULT '',"
    "  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP"
    ")",
    "CREATE TABLE permissions ("
    "  id INTEGER PRIMARY KEY AUTOINCREMENT,"
    "  tenant_id VARCHAR(36) NOT NULL DEFAULT '00000000000000000000000000000000',"
    "  code VARCHAR(100) NOT NULL,"
    "  description TEXT DEFAULT '',"
    "  UNIQUE (tenant_id, code)"
    ")",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_permissions_tenant_code ON permissions (tenant_id, code)",
    "CREATE TABLE roles ("
    "  id INTEGER PRIMARY KEY AUTOINCREMENT,"
    "  tenant_id VARCHAR(36) NOT NULL DEFAULT '00000000000000000000000000000000',"
    "  name VARCHAR(100) NOT NULL,"
    "  slug VARCHAR(100) NOT NULL,"
    "  description TEXT DEFAULT '',"
    "  is_system_role BOOLEAN DEFAULT 0,"
    "  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,"
    "  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,"
    "  UNIQUE (tenant_id, slug)"
    ")",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_roles_tenant_slug ON roles (tenant_id, slug)",
    "CREATE TABLE role_permissions ("
    "  role_id INTEGER NOT NULL REFERENCES roles(id) ON DELETE CASCADE,"
    "  permission_id INTEGER NOT NULL REFERENCES permissions(id) ON DELETE CASCADE,"
    "  tenant_id VARCHAR(36) NOT NULL DEFAULT '00000000000000000000000000000000',"
    "  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,"
    "  PRIMARY KEY (role_id, permission_id)"
    ")",
    "CREATE TABLE user_roles ("
    "  user_id VARCHAR(36) NOT NULL,"
    "  role_id INTEGER NOT NULL REFERENCES roles(id) ON DELETE CASCADE,"
    "  tenant_id VARCHAR(36) NOT NULL DEFAULT '00000000000000000000000000000000',"
    "  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,"
    "  PRIMARY KEY (user_id, role_id)"
    ")",
]

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def engine() -> AsyncEngine:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        for stmt in _DDL_STATEMENTS:
            await conn.exec_driver_sql(stmt)
    return engine


@pytest_asyncio.fixture
async def repo(engine: AsyncEngine) -> RoleRepo:
    return SqlalchemyRoleRepo(async_sessionmaker(engine, expire_on_commit=False))


async def _count(engine: AsyncEngine, sql: str) -> int:
    async with engine.connect() as conn:
        row = (await conn.exec_driver_sql(sql)).scalar_one()
    return int(row)


async def _one(engine: AsyncEngine, sql: str) -> int | str | None:
    async with engine.connect() as conn:
        return (await conn.exec_driver_sql(sql)).scalar()


async def test_seed_is_idempotent_and_tenant_scoped(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        from sqlalchemy import text

        await conn.execute(text("INSERT INTO tenants (id) VALUES (:t)"), {"t": DEFAULT_TENANT})

    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        first_roles = await seed_rbac(session)

    assert await _count(engine, "SELECT COUNT(*) FROM permissions") == len(PERMISSION_DEFINITIONS)
    assert await _count(engine, "SELECT COUNT(*) FROM roles") == len(ROLE_DEFINITIONS)
    assert await _count(engine, "SELECT COUNT(*) FROM role_permissions") > 0

    role_ids_first = sorted(role["id"] for role in first_roles)

    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        second_roles = await seed_rbac(session)

    role_ids_second = sorted(role["id"] for role in second_roles)
    assert role_ids_first == role_ids_second
    assert await _count(engine, "SELECT COUNT(*) FROM permissions") == len(PERMISSION_DEFINITIONS)
    assert await _count(engine, "SELECT COUNT(*) FROM roles") == len(ROLE_DEFINITIONS)

    assert (
        await _one(engine, "SELECT COUNT(*) FROM permissions WHERE tenant_id <> '00000000000000000000000000000000'")
        == 0
    )  # type: ignore[arg-type]


async def test_seed_role_permissions_creates_and_links(engine: AsyncEngine, repo: RoleRepo) -> None:
    async with engine.begin() as conn:
        await conn.exec_driver_sql(
            "INSERT INTO roles (id, tenant_id, name, slug, is_system_role) "
            "VALUES (1, '00000000000000000000000000000000', 'Tester', 'tester', 0)"
        )

    result = await repo.seed_role_permissions(RoleId(1), ["book.view", "book.search", "custom.perm"])

    assert isinstance(result, Ok)
    assert await _count(engine, "SELECT COUNT(*) FROM permissions") == 3
    assert await _one(engine, "SELECT COUNT(*) FROM role_permissions WHERE role_id = 1") == 3
    assert await _one(engine, "SELECT COUNT(*) FROM permissions WHERE code = 'custom.perm'") == 1
    assert (
        await _one(engine, "SELECT COUNT(*) FROM permissions WHERE tenant_id <> '00000000000000000000000000000000'")
        == 0
    )  # type: ignore[arg-type]


async def test_seed_role_permissions_prefers_tenant_owned_permission(engine: AsyncEngine, repo: RoleRepo) -> None:
    # System tenant owns a shared `book.search`; tenant A overrides it.
    async with engine.begin() as conn:
        await conn.exec_driver_sql(
            "INSERT INTO roles (id, tenant_id, name, slug, is_system_role) "
            "VALUES (1, '00000000000000000000000000000000', 'Sys', 'sys', 1), "
            "       (2, 'tenant-a', 'TenantA', 'tenant_a', 0)"
        )
        await conn.exec_driver_sql(
            "INSERT INTO permissions (tenant_id, code) VALUES "
            "('00000000000000000000000000000000', 'book.search'), "
            "('tenant-a', 'book.search')"
        )

    TenantContext.set(TENANT_A)
    try:
        result = await repo.seed_role_permissions(RoleId(2), ["book.search"])
    finally:
        TenantContext.reset()

    assert isinstance(result, Ok)
    sys_perm = await _one(
        engine,
        "SELECT id FROM permissions WHERE tenant_id = '00000000000000000000000000000000' AND code = 'book.search'",
    )
    tenant_perm = await _one(engine, "SELECT id FROM permissions WHERE tenant_id = 'tenant-a' AND code = 'book.search'")
    linked = await _one(engine, "SELECT permission_id FROM role_permissions WHERE role_id = 2")
    assert linked == tenant_perm
    assert linked != sys_perm


async def test_two_tenants_do_not_share_permission_links(engine: AsyncEngine, repo: RoleRepo) -> None:
    async with engine.begin() as conn:
        await conn.exec_driver_sql(
            "INSERT INTO roles (id, tenant_id, name, slug, is_system_role) "
            "VALUES (1, 'tenant-a', 'A', 'role_a', 0), "
            "       (2, 'tenant-b', 'B', 'role_b', 0)"
        )

    TenantContext.set(TENANT_A)
    try:
        await repo.seed_role_permissions(RoleId(1), ["book.search"])
    finally:
        TenantContext.reset()

    TenantContext.set(TENANT_B)
    try:
        await repo.seed_role_permissions(RoleId(2), ["book.search"])
    finally:
        TenantContext.reset()

    a_links = await _one(engine, "SELECT COUNT(*) FROM role_permissions WHERE role_id = 1")
    b_links = await _one(engine, "SELECT COUNT(*) FROM role_permissions WHERE role_id = 2")
    assert a_links == 1
    assert b_links == 1
    assert await _count(engine, "SELECT COUNT(*) FROM permissions") == 1

    TenantContext.set(TENANT_A)
    try:
        await repo.seed_role_permissions(RoleId(1), ["book.search"])
    finally:
        TenantContext.reset()
    assert await _one(engine, "SELECT COUNT(*) FROM role_permissions WHERE role_id = 1") == 1
