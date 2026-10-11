"""Phase 4 — tenant-scoped write paths and uniqueness (R25/R26).

Two layers of verification:

1. Static model checks — the ORM models must declare tenant-scoped unique
   constraints (``achievements.key``, ``user_identities`` provider identity,
   ``daily_checkins``, ``user_downloads``) instead of global ones, matching
   migration 0055 and the regenerated ``neon_database.sql``.

2. Behavioural checks against an in-memory SQLite schema mirroring the final
   migrated Postgres shape.  The Phase 4 write paths must inject ``tenant_id``
   from ``TenantContext`` and every read must be filtered, so two tenants can
   never see each other's rows.
"""

from __future__ import annotations

from datetime import date

import pytest
import pytest_asyncio
from sqlalchemy import UniqueConstraint
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from domain.entities.gamification import DailyCheckin, UserGamification
from infrastructure.adapters.sqlalchemy_content_report_repo import SqlalchemyContentReportRepo
from infrastructure.adapters.sqlalchemy_gamification_repo import SqlalchemyGamificationRepo
from infrastructure.adapters.sqlalchemy_rbac_repo import SqlalchemyRoleRepo
from infrastructure.adapters.sqlalchemy_self_pub_repo import SqlalchemySelfPubRepo
from shared.errors import AppError
from shared.ids import RoleId, UserId
from shared.result import Err, Ok
from shared.tenant_context import TenantContext

DEFAULT_TENANT = "00000000000000000000000000000000"
TENANT_A = "tenant-a"
TENANT_B = "tenant-b"


# --------------------------------------------------------------------------
# 1. Static model checks (no DB)
# --------------------------------------------------------------------------


def _unique_col_sets(model: type) -> set[tuple[str, ...]]:
    return {
        tuple(col.name for col in constraint.columns)
        for constraint in model.__table__.constraints
        if isinstance(constraint, UniqueConstraint)
    }


class TestModelConstraintsAreTenantScoped:
    def test_achievements_key_is_not_globally_unique(self) -> None:
        from infrastructure.database.gamification_models import AchievementModel

        key_col = AchievementModel.__table__.c.key
        assert not key_col.unique
        assert ("tenant_id", "key") in _unique_col_sets(AchievementModel)

    def test_user_identities_uniqueness_is_tenant_scoped(self) -> None:
        from infrastructure.database.auth_models_user import UserIdentityModel

        assert ("provider", "provider_identity") not in _unique_col_sets(UserIdentityModel)
        assert ("tenant_id", "provider", "provider_identity") in _unique_col_sets(UserIdentityModel)

    def test_daily_checkins_uniqueness_is_tenant_scoped(self) -> None:
        from infrastructure.database.gamification_models import DailyCheckinModel

        assert ("user_id", "checkin_date") not in _unique_col_sets(DailyCheckinModel)
        assert ("tenant_id", "user_id", "checkin_date") in _unique_col_sets(DailyCheckinModel)

    def test_user_downloads_uniqueness_is_tenant_scoped(self) -> None:
        from infrastructure.database.offline_models import OfflineDownloadModel

        assert ("user_id", "book_id", "device_id") not in _unique_col_sets(OfflineDownloadModel)
        assert ("tenant_id", "user_id", "book_id", "device_id") in _unique_col_sets(OfflineDownloadModel)

    def test_user_identities_tenant_id_matches_migration_0007(self) -> None:
        from infrastructure.database.auth_models_user import UserIdentityModel

        col = UserIdentityModel.__table__.c.tenant_id
        assert col.nullable is False
        assert col.server_default is not None


# --------------------------------------------------------------------------
# 2. Behavioural checks on an in-memory SQLite schema
# --------------------------------------------------------------------------

_DDL_STATEMENTS: list[str] = [
    "CREATE TABLE tenants ("
    "  id VARCHAR(36) PRIMARY KEY,"
    "  name VARCHAR(255) NOT NULL DEFAULT '',"
    "  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP"
    ")",
    "CREATE TABLE user_accounts ("
    "  id VARCHAR(36) PRIMARY KEY,"
    "  tenant_id VARCHAR(36) NOT NULL DEFAULT '00000000000000000000000000000000',"
    "  email VARCHAR(255) NOT NULL DEFAULT '',"
    "  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP"
    ")",
    "CREATE TABLE user_gamification ("
    "  user_id VARCHAR(36) PRIMARY KEY REFERENCES user_accounts(id) ON DELETE CASCADE,"
    "  tenant_id VARCHAR(36) NOT NULL DEFAULT '00000000000000000000000000000000',"
    "  current_streak INTEGER DEFAULT 0 NOT NULL,"
    "  longest_streak INTEGER DEFAULT 0 NOT NULL,"
    "  total_points INTEGER DEFAULT 0 NOT NULL,"
    "  last_active_date DATE,"
    "  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,"
    "  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP"
    ")",
    "CREATE TABLE daily_checkins ("
    "  id VARCHAR(36) PRIMARY KEY,"
    "  tenant_id VARCHAR(36) NOT NULL DEFAULT '00000000000000000000000000000000'"
    "    REFERENCES tenants(id),"
    "  user_id VARCHAR(36) NOT NULL REFERENCES user_accounts(id) ON DELETE CASCADE,"
    "  checkin_date DATE NOT NULL,"
    "  points_earned INTEGER DEFAULT 10 NOT NULL,"
    "  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,"
    "  CONSTRAINT uq_daily_checkins_user_date UNIQUE (tenant_id, user_id, checkin_date)"
    ")",
    "CREATE TABLE achievements ("
    "  id VARCHAR(36) PRIMARY KEY,"
    "  key VARCHAR(50) NOT NULL,"
    "  tenant_id VARCHAR(36) NOT NULL DEFAULT '00000000000000000000000000000000'"
    "    REFERENCES tenants(id),"
    "  title VARCHAR(255) NOT NULL,"
    "  description TEXT DEFAULT '',"
    "  points INTEGER DEFAULT 100 NOT NULL,"
    "  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,"
    "  CONSTRAINT uq_achievements_tenant_key UNIQUE (tenant_id, key)"
    ")",
    "CREATE TABLE user_achievements ("
    "  user_id VARCHAR(36) NOT NULL REFERENCES user_accounts(id) ON DELETE CASCADE,"
    "  achievement_id VARCHAR(36) NOT NULL REFERENCES achievements(id),"
    "  tenant_id VARCHAR(36) NOT NULL DEFAULT '00000000000000000000000000000000',"
    "  earned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,"
    "  PRIMARY KEY (user_id, achievement_id)"
    ")",
    "CREATE TABLE content_reports ("
    "  id VARCHAR(36) PRIMARY KEY,"
    "  tenant_id VARCHAR(36) NOT NULL DEFAULT '00000000000000000000000000000000',"
    "  book_id INTEGER,"
    "  reporter_id VARCHAR(36),"
    "  reason VARCHAR(50) NOT NULL,"
    "  description TEXT DEFAULT '',"
    "  status VARCHAR(30) DEFAULT 'open' NOT NULL,"
    "  resolved_by VARCHAR(36),"
    "  resolution_note TEXT DEFAULT '',"
    "  resolved_at TIMESTAMP,"
    "  target_type VARCHAR(30) DEFAULT 'book' NOT NULL,"
    "  target_id VARCHAR(36),"
    "  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,"
    "  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP"
    ")",
    "CREATE TABLE self_pub_submissions ("
    "  id VARCHAR(36) PRIMARY KEY,"
    "  tenant_id VARCHAR(36) NOT NULL DEFAULT '00000000000000000000000000000000',"
    "  user_id VARCHAR(36) NOT NULL REFERENCES user_accounts(id) ON DELETE CASCADE,"
    "  title TEXT NOT NULL,"
    "  author TEXT NOT NULL,"
    "  description TEXT DEFAULT '',"
    "  tags TEXT DEFAULT '',"
    "  category_id INTEGER,"
    "  file_url TEXT NOT NULL,"
    "  file_size_mb REAL DEFAULT 0 NOT NULL,"
    "  license_type VARCHAR(50) NOT NULL,"
    "  license_url TEXT,"
    "  status VARCHAR(30) DEFAULT 'pending' NOT NULL,"
    "  reviewed_by VARCHAR(36),"
    "  review_note TEXT DEFAULT '',"
    "  book_id INTEGER,"
    "  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,"
    "  reviewed_at TIMESTAMP,"
    "  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP"
    ")",
    "CREATE TABLE roles ("
    "  id INTEGER PRIMARY KEY AUTOINCREMENT,"
    "  tenant_id VARCHAR(36) NOT NULL DEFAULT '00000000000000000000000000000000',"
    "  name VARCHAR(100) NOT NULL,"
    "  slug VARCHAR(100) NOT NULL,"
    "  is_system_role BOOLEAN DEFAULT 0,"
    "  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,"
    "  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP"
    ")",
    "CREATE TABLE user_roles ("
    "  user_id VARCHAR(36) NOT NULL REFERENCES user_accounts(id) ON DELETE CASCADE,"
    "  role_id INTEGER NOT NULL REFERENCES roles(id) ON DELETE CASCADE,"
    "  tenant_id VARCHAR(36) NOT NULL DEFAULT '00000000000000000000000000000000',"
    "  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,"
    "  PRIMARY KEY (user_id, role_id)"
    ")",
]


@pytest_asyncio.fixture
async def engine() -> AsyncEngine:
    async_engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with async_engine.begin() as conn:
        await conn.exec_driver_sql("PRAGMA foreign_keys = ON")
        for stmt in _DDL_STATEMENTS:
            await conn.exec_driver_sql(stmt)
        for tenant in (DEFAULT_TENANT, TENANT_A, TENANT_B):
            await conn.exec_driver_sql("INSERT INTO tenants (id) VALUES (?)", (tenant,))
    return async_engine


@pytest_asyncio.fixture
async def session_factory(engine: AsyncEngine) -> async_sessionmaker:
    return async_sessionmaker(engine, expire_on_commit=False)


async def _one(engine: AsyncEngine, sql: str, params: tuple[object, ...] = ()) -> object | None:
    async with engine.connect() as conn:
        return (await conn.exec_driver_sql(sql, params)).scalar()


async def _insert(
    engine: AsyncEngine,
    sql: str,
    params: tuple[object, ...],
) -> None:
    async with engine.begin() as conn:
        await conn.exec_driver_sql(sql, params)


async def _seed_users(engine: AsyncEngine) -> None:
    for tenant, user in ((TENANT_A, "user-a"), (TENANT_B, "user-b")):
        await _insert(engine, "INSERT INTO user_accounts (id, tenant_id) VALUES (?, ?)", (user, tenant))


@pytest.mark.asyncio
class TestDailyCheckinsCompositeUnique:
    async def test_same_user_date_allowed_across_tenants(self, engine: AsyncEngine) -> None:
        await _seed_users(engine)
        await _insert(
            engine,
            "INSERT INTO daily_checkins (id, tenant_id, user_id, checkin_date) VALUES (?, ?, ?, ?)",
            ("c1", TENANT_A, "user-a", "2026-01-01"),
        )
        # 0055 widens the OS-unique key to (tenant_id, user_id, checkin_date):
        # a second tenant may record the same user+date without a conflict.
        await _insert(
            engine,
            "INSERT INTO daily_checkins (id, tenant_id, user_id, checkin_date) VALUES (?, ?, ?, ?)",
            ("c2", TENANT_B, "user-a", "2026-01-01"),
        )
        count = await _one(engine, "SELECT COUNT(*) FROM daily_checkins")
        assert count == 2

    async def test_same_tenant_duplicate_still_rejected(self, engine: AsyncEngine) -> None:
        await _seed_users(engine)
        await _insert(
            engine,
            "INSERT INTO daily_checkins (id, tenant_id, user_id, checkin_date) VALUES (?, ?, ?, ?)",
            ("c1", TENANT_A, "user-a", "2026-01-01"),
        )
        with pytest.raises(IntegrityError):
            await _insert(
                engine,
                "INSERT INTO daily_checkins (id, tenant_id, user_id, checkin_date) VALUES (?, ?, ?, ?)",
                ("c2", TENANT_A, "user-a", "2026-01-01"),
            )


@pytest.mark.asyncio
class TestGamificationRepoTenantScoping:
    async def test_checkin_rows_carry_tenant_id(self, engine: AsyncEngine, session_factory) -> None:
        await _seed_users(engine)
        repo = SqlalchemyGamificationRepo(session_factory)
        checkin = DailyCheckin(id="c1", user_id=UserId("user-a"), checkin_date=date(2026, 1, 1))

        TenantContext.set(TENANT_A)
        try:
            result = await repo.record_checkin(UserGamification(user_id=UserId("user-a")), checkin, [])
        finally:
            TenantContext.reset()

        assert isinstance(result, Ok)
        assert await _one(engine, "SELECT tenant_id FROM daily_checkins WHERE id = 'c1'") == TENANT_A
        assert await _one(engine, "SELECT tenant_id FROM user_gamification WHERE user_id = 'user-a'") == TENANT_A

    async def test_reads_are_filtered_per_tenant(self, engine: AsyncEngine, session_factory) -> None:
        await _seed_users(engine)
        repo = SqlalchemyGamificationRepo(session_factory)
        checkin = DailyCheckin(id="c1", user_id=UserId("user-a"), checkin_date=date(2026, 1, 1))

        TenantContext.set(TENANT_A)
        try:
            await repo.record_checkin(UserGamification(user_id=UserId("user-a")), checkin, [])
        finally:
            TenantContext.reset()

        TenantContext.set(TENANT_B)
        try:
            hidden = await repo.get_checkin_for_date(UserId("user-a"), date(2026, 1, 1))
            hidden_list = await repo.list_checkins(UserId("user-a"))
        finally:
            TenantContext.reset()

        assert hidden == Ok(None)
        assert isinstance(hidden_list, Ok) and hidden_list.value == []

        TenantContext.set(TENANT_A)
        try:
            visible = await repo.get_checkin_for_date(UserId("user-a"), date(2026, 1, 1))
            visible_list = await repo.list_checkins(UserId("user-a"))
        finally:
            TenantContext.reset()

        assert isinstance(visible, Ok) and visible.value is not None and visible.value.id == "c1"
        assert isinstance(visible_list, Ok) and len(visible_list.value) == 1


@pytest.mark.asyncio
class TestComplianceReposTenantScoping:
    async def test_content_report_isolation(self, engine: AsyncEngine, session_factory) -> None:
        await _seed_users(engine)
        from domain.entities.content_report import ContentReport

        repo = SqlalchemyContentReportRepo(session_factory)
        TenantContext.set(TENANT_A)
        try:
            await repo.create(ContentReport(id="r1", book_id=1, reporter_id="user-a", reason="spam"))
        finally:
            TenantContext.reset()

        TenantContext.set(TENANT_B)
        try:
            hidden = await repo.list_open()
            get_result = await repo.get_by_id("r1")
        finally:
            TenantContext.reset()
        assert isinstance(hidden, Ok) and hidden.value == []
        assert get_result == Err(AppError.NOT_FOUND)

        TenantContext.set(TENANT_A)
        try:
            visible = await repo.list_open()
            listing = await repo.list_by_reporter("user-a")
        finally:
            TenantContext.reset()
        assert isinstance(visible, Ok) and [r.id for r in visible.value] == ["r1"]
        assert isinstance(listing, Ok) and len(listing.value) == 1

    async def test_self_pub_isolation(self, engine: AsyncEngine, session_factory) -> None:
        await _seed_users(engine)
        from domain.entities.self_pub_submission import SelfPubSubmission

        repo = SqlalchemySelfPubRepo(session_factory)
        TenantContext.set(TENANT_A)
        try:
            await repo.create(
                SelfPubSubmission(
                    id="s1",
                    user_id="user-a",
                    title="Title",
                    author="Author",
                    file_url="file.pdf",
                    license_type="open",
                )
            )
        finally:
            TenantContext.reset()

        TenantContext.set(TENANT_B)
        try:
            hidden = await repo.list_pending()
            get_result = await repo.get_by_id("s1")
            by_user = await repo.list_by_user(UserId("user-a"))
        finally:
            TenantContext.reset()
        assert isinstance(hidden, Ok) and hidden.value == []
        assert get_result == Err(AppError.NOT_FOUND)
        assert isinstance(by_user, Ok) and by_user.value == []

        TenantContext.set(TENANT_A)
        try:
            visible = await repo.list_pending()
            listing = await repo.list_by_user(UserId("user-a"))
        finally:
            TenantContext.reset()
        assert isinstance(visible, Ok) and [s.id for s in visible.value] == ["s1"]
        assert isinstance(listing, Ok) and len(listing.value) == 1


@pytest.mark.asyncio
class TestRbacAssignRoleTenantScoping:
    async def test_assign_role_to_user_stores_tenant_id(self, engine: AsyncEngine, session_factory) -> None:
        await _seed_users(engine)
        await _insert(
            engine,
            "INSERT INTO roles (id, tenant_id, name, slug, is_system_role) VALUES (?, ?, ?, ?, ?)",
            (1, DEFAULT_TENANT, "Reader", "reader", 1),
        )
        repo = SqlalchemyRoleRepo(session_factory)

        TenantContext.set(TENANT_A)
        try:
            result = await repo.assign_role_to_user(UserId("user-a"), RoleId(1))
        finally:
            TenantContext.reset()

        assert isinstance(result, Ok)
        assert await _one(engine, "SELECT tenant_id FROM user_roles WHERE user_id = 'user-a'") == TENANT_A

    async def test_assign_without_context_uses_server_default(self, engine: AsyncEngine, session_factory) -> None:
        await _seed_users(engine)
        await _insert(
            engine,
            "INSERT INTO roles (id, tenant_id, name, slug, is_system_role) VALUES (?, ?, ?, ?, ?)",
            (1, DEFAULT_TENANT, "Reader", "reader", 1),
        )
        repo = SqlalchemyRoleRepo(session_factory)

        result = await repo.assign_role_to_user(UserId("user-b"), RoleId(1))

        assert isinstance(result, Ok)
        assert await _one(engine, "SELECT tenant_id FROM user_roles WHERE user_id = 'user-b'") == DEFAULT_TENANT


# --------------------------------------------------------------------------
# 3. Seed path — system-tenant fallback stays intact
# --------------------------------------------------------------------------


@pytest.mark.asyncio
class TestDefaultsZeroState:
    async def test_get_user_state_returns_zero_state_when_absent(self, engine: AsyncEngine, session_factory) -> None:
        await _seed_users(engine)
        repo = SqlalchemyGamificationRepo(session_factory)

        TenantContext.set(TENANT_B)
        try:
            state = await repo.get_user_state(UserId("user-b"))
        finally:
            TenantContext.reset()

        assert isinstance(state, Ok)
        assert state.value.current_streak == 0
        assert state.value.total_points == 0
