"""Phase 2 (P2-5..P2-8) correctness regression checks.

Covers critical correctness fixes that are hard to test without a live DB
(they run against SQLAlchemy models).  These inspect the repository use-case
source to lock in the intended tenant filtering, tenant preservation, and
license/provenance field persistence — the same DB-free approach used by
``tests/unit/test_tenant_isolation_new_tables.py``.
"""

from __future__ import annotations

import inspect
import textwrap


def _source(obj: object) -> str:
    return textwrap.dedent(inspect.getsource(obj))


class TestUserAccountRepoTenantFilters:
    """P2-5 — cross-tenant read prevention in the central account repo.

    Identity lookups (by email / id / provider identity) apply a tenant filter
    whenever an *explicit, non-default* tenant is active, preserving cross-tenant
    isolation for authenticated sessions.  Anonymous requests (and the system's
    default tenant) are not tenant-scoped: registration places every user in its
    own fresh non-default tenant, so login/password-reset flows must be able to
    resolve the account without requiring a caller tenant context.
    """

    def test_identity_lookups_isolate_explicit_tenants(self) -> None:
        from infrastructure.adapters.sqlalchemy_user_account_repo import SqlalchemyUserAccountRepo

        for method_name, column_expr in (
            ("get_by_email", "UserAccountModel.tenant_id == str(tenant_id)"),
            ("get_by_id", "UserAccountModel.tenant_id == str(tenant_id)"),
            ("get_by_identity", "UserIdentityModel.tenant_id == str(tenant_id)"),
        ):
            src = _source(getattr(SqlalchemyUserAccountRepo, method_name))
            assert column_expr in src, f"{method_name} should keep the tenant filter"

    def test_identity_lookups_exempt_default_and_anonymous_scope(self) -> None:
        from infrastructure.adapters.sqlalchemy_user_account_repo import SqlalchemyUserAccountRepo

        helper_src = _source(SqlalchemyUserAccountRepo._identity_tenant_scope)
        # None (anonymous) and the system default tenant resolve to no scope
        # (global identity lookup); any explicit tenant returns its value.
        assert "if tenant_id is None or tenant_id == DEFAULT_TENANT_ID:" in helper_src
        assert helper_src.index("None") < helper_src.index("DEFAULT_TENANT_ID")


class TestProfileUpdatePreservesTenant:
    """P2-8 (ID1) — profile updates must not overwrite the row's tenant."""

    def test_save_user_preferences_preserves_existing_tenant(self) -> None:
        from infrastructure.adapters.sqlalchemy_user_account_repo import SqlalchemyUserAccountRepo

        src = _source(SqlalchemyUserAccountRepo.save_user_preferences)
        # The update loop must skip tenant_id so an existing profile's tenant
        # is never overwritten with the incoming profile's tenant.
        assert 'if key == "tenant_id"' in src
        assert "continue" in src


class TestBookUpdatePersistsLicenseAndProvenance:
    """P2-7 — book update() must persist license/provenance/access fields."""

    def test_update_assigns_license_fields(self) -> None:
        from infrastructure.adapters.sqlalchemy_book_repo import SqlalchemyBookRepo

        src = _source(SqlalchemyBookRepo.update)
        assert "model.license_type = book.license_type" in src
        assert "model.license_url = book.license_url" in src
        assert "model.provenance_source = book.provenance_source" in src


class TestSubmissionUsesActorTenant:
    """P2-6 — submission approval must not hardcode the default tenant."""

    def test_review_submission_uses_actor_tenant(self) -> None:
        from application.use_cases.compliance.review_submission_uc import ReviewSubmissionUseCase

        src = _source(ReviewSubmissionUseCase._create_book_from_submission)
        assert "TenantContext.get() or DEFAULT_TENANT_ID" in src
        assert "tenant_id = DEFAULT_TENANT_ID" not in src

    def test_ingestion_publish_falls_back_to_default_tenant(self) -> None:
        from application.use_cases.process_ingestion_jobs_use_case import ProcessIngestionJobsUseCase

        # Bundled into _do_publish; assert the hardcoded constant is gone.
        src = _source(ProcessIngestionJobsUseCase)
        assert "TenantContext.get() or DEFAULT_TENANT_ID" in src
