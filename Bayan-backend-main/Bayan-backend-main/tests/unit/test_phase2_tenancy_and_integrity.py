"""Phase 2 — F-12/F-13/F-14/T-13 model↔DB re-sync verification (unit).

These tests statically inspect the SQLAlchemy ORM models (no DB required)
to lock in the Phase 2 tenancy + integrity work:

  * F-12: every previously-unscoped table now declares ``tenant_id`` on its
    ORM model with a ``tenants`` FK and a tenant index.
  * F-13: ``role.slug`` is per-tenant unique (no global unique index).
  * F-14: ``updated_at`` / ``user_id_uuid`` / ``book_id_uuid`` columns that
    the DB migrations added are now mirrored on the models.
  * T-13: the composite/trigram/GIN indexes defined in migration 0046 are
    declared on the corresponding models.
  * 6.6: ``AuditRepo`` exposes ``get_recent_admin_grant_event`` and the admin
    use-case uses it (targeted read instead of a 1000-row scan).
"""

from __future__ import annotations

import inspect
import textwrap


def _column_types(column_attr) -> tuple[bool, bool]:
    """Return (has_foreign_key, is_indexed) for a mapped column."""
    fk = bool([f for f in column_attr.foreign_keys if f.target_fullname.startswith("tenants.")])
    indexed = bool(column_attr.index)
    return fk, indexed


# Every table that lacked tenant_id pre-Phase-2 and now must declare it.
_NEWLY_SCOPED: dict[str, str] = {
    "conversations": "ConversationModel",
    "chat_messages": "ChatMessageModel",
    "reader_bookmarks": "BookmarkModel",
    "reader_notes": "ReaderNoteModel",
    "reading_progress": "ReadingProgressModel",
    "reviews": "ReviewModel",
    "review_helpful": "ReviewHelpfulModel",
    "notifications": "NotificationModel",
    "notification_preferences": "NotificationPreferenceModel",
    "user_gamification": "UserGamificationModel",
    "daily_checkins": "DailyCheckinModel",
    "user_achievements": "UserAchievementModel",
    "content_reports": "ContentReportModel",
    "self_pub_submissions": "SelfPubSubmissionModel",
    "user_downloads": "OfflineDownloadModel",
    "book_ingestion_jobs": "BookIngestionJobModel",
    "user_roles": "UserRoleModel",
    "role_permissions": "RolePermissionModel",
    "recovery_codes": "RecoveryCodeModel",
    "book_contents": "BookContentModel",
    "achievements": "AchievementModel",
    "permissions": "PermissionModel",
    "discover_seasonal": "DiscoverSeasonalModel",
}


def _get_model(model_name: str):
    from infrastructure.database import (
        auth_models_rbac,
        auth_models_session,
        auth_models_user,
        book_models,
        chat_models,
        compliance_models,
        gamification_models,
        ingestion_models,
        notification_models,
        offline_models,
        reader_models,
        review_models,
    )

    for mod in (
        chat_models,
        reader_models,
        review_models,
        notification_models,
        gamification_models,
        compliance_models,
        offline_models,
        ingestion_models,
        auth_models_rbac,
        auth_models_session,
        auth_models_user,
        book_models,
    ):
        cls = getattr(mod, model_name, None)
        if cls is not None:
            return cls
    raise AssertionError(f"model {model_name} not found")


class TestF12TenantIdOnAllScopedModels:
    """F-12 — every table that no longer relies on indirect isolation now
    declares an indexed, tenant-referencing ``tenant_id``."""

    def test_every_newly_scoped_table_declares_tenant_id(self) -> None:
        for table, model_name in _NEWLY_SCOPED.items():
            model = _get_model(model_name)
            assert hasattr(model, "tenant_id"), f"{table} model lacks tenant_id"
            fk, indexed = _column_types(model.tenant_id)
            assert fk, f"{table}.tenant_id must have a tenants FK"
            assert indexed, f"{table}.tenant_id must be indexed"


class TestF13RoleSlugPerTenantUnique:
    """F-13 — roles.slug must not be globally unique anymore."""

    def test_role_slug_is_not_globally_unique(self) -> None:
        from infrastructure.database.auth_models_rbac import RoleModel

        col = RoleModel.__table__.c.slug
        global_unique = any(
            len(ix.columns) == 1 and ix.columns[0] is col and ix.unique for ix in RoleModel.__table__.indexes
        )
        assert not global_unique, "roles.slug still has a global unique index"

    def test_role_tenant_slug_composite_unique_declared(self) -> None:
        from infrastructure.database.auth_models_rbac import RoleModel

        names = {c.name for c in RoleModel.__table__.constraints}
        assert "uq_roles_tenant_slug" in names, "tenant-scoped slug unique constraint missing"


class TestF14UpdatedAtSync:
    """F-14 — updated_at columns added by migration 0037 are on the models."""

    def test_updated_at_present_on_0037_tables(self) -> None:
        checks = {
            "NotificationModel": "notifications",
            "NotificationPreferenceModel": "notification_preferences",
            "BookmarkModel": "reader_bookmarks",
            "ReaderNoteModel": "reader_notes",
            "BookContentModel": "book_contents",
            "ChatMessageModel": "chat_messages",
            "ContentReportModel": "content_reports",
            "SelfPubSubmissionModel": "self_pub_submissions",
            "ReviewHelpfulModel": "review_helpful",
            "CategoryModel": "categories",
            "UserRoleModel": "user_roles",
            "RolePermissionModel": "role_permissions",
            "UserProfileModel": "user_profiles",
        }
        for model_name, table in checks.items():
            model = _get_model(model_name)
            assert hasattr(model, "updated_at"), f"{table} model lacks updated_at"

    def test_notification_outbox_uuid_columns(self) -> None:
        from infrastructure.database.orm_models import NotificationOutboxModel

        cols = NotificationOutboxModel.__table__.c
        assert "user_id_uuid" in cols
        assert "book_id_uuid" in cols


class TestT13CompositeIndexesDeclared:
    """T-13 — the composite/trigram indexes from migration 0046 are on models."""

    def test_composite_indexes_present(self) -> None:
        from infrastructure.database.models import Base

        index_names = {ix.name for table in Base.metadata.sorted_tables for ix in table.indexes}
        for expected in (
            "ix_reviews_book_id_created_at",
            "ix_notifications_user_id_read",
            "ix_login_events_user_id_attempted_at",
            "ix_recently_viewed_user_id_viewed_at",
            "ix_chat_messages_conversation_created_at",
            "ix_book_ingestion_jobs_status_created_at",
            "ix_content_reports_book_id_status",
            "ix_content_reports_status_created_at",
            "ix_books_tenant_id_added_date",
            "ix_authors_name_trgm",
            "ix_discover_seasonal_book_ids_gin",
        ):
            assert expected in index_names, f"index {expected} not declared on any model"


class Test66AdminAuditTargetedRead:
    """6.6 — no more 1000-row audit scan for admin grant resolution."""

    def test_audit_repo_exposes_targeted_grant_query(self) -> None:
        from application.ports.repositories.audit_repo import AuditRepo

        assert hasattr(AuditRepo, "get_recent_admin_grant_event")

    def test_use_case_uses_targeted_query_not_scan(self) -> None:
        from application.admin import manage_admin_users_use_case as uc_mod

        src = textwrap.dedent(inspect.getsource(uc_mod))
        assert "get_recent_admin_grant_event" in src, "use case should call the targeted query"
        assert "get_recent_events(limit=1000)" not in src

    def test_adapter_implements_targeted_query(self) -> None:
        from infrastructure.adapters.sqlalchemy_audit_repo import SqlalchemyAuditRepo

        assert hasattr(SqlalchemyAuditRepo, "get_recent_admin_grant_event")


class TestF13PkStrategyModule:
    """F-13 — the PK strategy documentation module is importable."""

    def test_pk_strategy_has_no_global_slug_definition(self) -> None:
        from infrastructure.database.pk_strategy import LEGACY_INTEGER_PK_TABLES, UUID_PK_TABLES

        assert "roles" in LEGACY_INTEGER_PK_TABLES
        assert "user_downloads" in LEGACY_INTEGER_PK_TABLES
        assert "tenants" in UUID_PK_TABLES and "chat_messages" in UUID_PK_TABLES
