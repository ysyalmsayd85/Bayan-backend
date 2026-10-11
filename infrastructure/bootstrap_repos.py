"""infrastructure/bootstrap_repos.py.

Repository adapter wiring — all SQLAlchemy repos registered in the DI container.
Extracted from bootstrap.py to reduce the 1870-line monolith.

Phase markers preserved from original bootstrap.py for traceability.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.ext.asyncio import async_sessionmaker

from application.ports.repositories.admin_repo import AdminRepo
from application.ports.repositories.api_key_repo import ApiKeyRepo
from application.ports.repositories.audit_repo import AuditRepo
from application.ports.repositories.author_repo import AuthorRepo
from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.book_request_repo import BookRequestRepo
from application.ports.repositories.category_repo import CategoryRepo
from application.ports.repositories.daily_queue_repo import DailyQueueRepo
from application.ports.repositories.ingestion_job_repo import IngestionJobRepo
from application.ports.repositories.library_repo import LibraryRepo
from application.ports.repositories.tenant_repo import TenantRepo
from infrastructure.adapters.sqlalchemy_admin_repo import SqlalchemyAdminRepo
from infrastructure.adapters.sqlalchemy_api_key_repo import SqlalchemyApiKeyRepo
from infrastructure.adapters.sqlalchemy_audit_repo import SqlalchemyAuditRepo
from infrastructure.adapters.sqlalchemy_author_repo import SqlalchemyAuthorRepo
from infrastructure.adapters.sqlalchemy_book_repo import SqlalchemyBookRepo
from infrastructure.adapters.sqlalchemy_book_request_repo import SqlalchemyBookRequestRepo
from infrastructure.adapters.sqlalchemy_category_repo import SqlalchemyCategoryRepo
from infrastructure.adapters.sqlalchemy_daily_queue_repo import SqlalchemyDailyQueueRepo
from infrastructure.adapters.sqlalchemy_ingestion_job_repo import SqlalchemyIngestionJobRepo
from infrastructure.adapters.sqlalchemy_library_repo import SqlalchemyLibraryRepo
from infrastructure.adapters.sqlalchemy_tenant_repo import SqlalchemyTenantRepo
from infrastructure.adapters.sqlalchemy_user_account_repo import SqlalchemyUserAccountRepo
from infrastructure.admin_seeder import ensure_super_admin
from infrastructure.env_helpers import optional_env as _optional_env
from infrastructure.env_helpers import require_env as _require_env
from infrastructure.web_admin_seeder import ensure_super_admin_emails

logger = logging.getLogger(__name__)


class ReposResult:
    """Container for all created repositories, passed to subsequent setup phases."""

    def __init__(self) -> None:
        self.auth_session_factory: async_sessionmaker | None = None
        self.book_repo: SqlalchemyBookRepo | None = None
        self.author_repo: Any = None
        self.admin_repo: SqlalchemyAdminRepo | None = None
        self.audit_repo: SqlalchemyAuditRepo | None = None
        self.daily_queue_repo: SqlalchemyDailyQueueRepo | None = None
        self.request_repo: SqlalchemyBookRequestRepo | None = None
        self.category_repo: SqlalchemyCategoryRepo | None = None
        self.tenant_repo: SqlalchemyTenantRepo | None = None
        self.library_repo: SqlalchemyLibraryRepo | None = None
        self.ingestion_job_repo: SqlalchemyIngestionJobRepo | None = None
        self.api_key_repo: SqlalchemyApiKeyRepo | None = None
        # Auth repos
        self.auth_user_repo: SqlalchemyUserAccountRepo | None = None
        self.auth_identity_repo: Any = None
        self.auth_session_repo: Any = None
        self.auth_role_repo: Any = None
        self.auth_login_event_repo: Any = None


async def setup_repositories(
    bot: Any,
    settings: Any,
) -> ReposResult:
    """Wire all repository adapters and register in DI container.

    Returns a ReposResult with all created repository instances for
    use by subsequent setup phases (auth, features).

    """
    _di = bot._di_container
    result = ReposResult()

    from infrastructure.database.engine import get_async_session_factory

    auth_session_factory = get_async_session_factory()
    result.auth_session_factory = auth_session_factory

    # ── Repositories ──────────────────────────────────────────────────────
    logger.info("[Bootstrap] Wiring repositories …")

    result.book_repo = SqlalchemyBookRepo(session_factory=auth_session_factory)
    result.author_repo = SqlalchemyAuthorRepo(session_factory=auth_session_factory)
    result.admin_repo = SqlalchemyAdminRepo(session_factory=auth_session_factory)
    result.audit_repo = SqlalchemyAuditRepo(
        session_factory=auth_session_factory,
        hmac_key=settings.AUDIT_HMAC_KEY,
    )
    result.daily_queue_repo = SqlalchemyDailyQueueRepo(session_factory=auth_session_factory)
    result.request_repo = SqlalchemyBookRequestRepo(session_factory=auth_session_factory)
    result.category_repo = SqlalchemyCategoryRepo(session_factory=auth_session_factory)
    result.tenant_repo = SqlalchemyTenantRepo(session_factory=auth_session_factory)
    result.library_repo = SqlalchemyLibraryRepo(session_factory=auth_session_factory)
    result.ingestion_job_repo = SqlalchemyIngestionJobRepo(session_factory=auth_session_factory)
    result.api_key_repo = SqlalchemyApiKeyRepo(session_factory=auth_session_factory)

    # Ensure the super-admin row exists
    try:
        admin_id_int = int(_require_env("ADMIN_ID"))
    except ValueError as exc:
        raise RuntimeError(f"ADMIN_ID env var must be an integer: {exc}") from exc
    admin_username = _optional_env("ADMIN_USERNAME") or None
    admin_full_name = _optional_env("ADMIN_FULL_NAME") or None
    await ensure_super_admin(
        admin_repo=result.admin_repo,
        admin_id=admin_id_int,
        username=admin_username,
        full_name=admin_full_name,
    )

    # Auth repos (moved up for web super-admin seeding below)
    from infrastructure.adapters.sqlalchemy_identity_repo import SqlalchemyIdentityRepo
    from infrastructure.adapters.sqlalchemy_login_event_repo import SqlalchemyLoginEventRepo
    from infrastructure.adapters.sqlalchemy_rbac_repo import SqlalchemyRoleRepo
    from infrastructure.adapters.sqlalchemy_session_repo import SqlalchemySessionRepo

    result.auth_user_repo = SqlalchemyUserAccountRepo(session_factory=auth_session_factory)
    result.auth_identity_repo = SqlalchemyIdentityRepo(session_factory=auth_session_factory)
    result.auth_session_repo = SqlalchemySessionRepo(session_factory=auth_session_factory)
    result.auth_role_repo = SqlalchemyRoleRepo(session_factory=auth_session_factory)
    result.auth_login_event_repo = SqlalchemyLoginEventRepo(session_factory=auth_session_factory)

    # Ensure the web super-admin emails are elevated (idempotent)
    try:
        await ensure_super_admin_emails(
            user_repo=result.auth_user_repo,
            role_repo=result.auth_role_repo,
            super_admin_emails=settings.SUPER_ADMIN_EMAILS,
        )
    except Exception as exc:
        logger.error(
            "[Bootstrap] Web super-admin seeding failed (non-fatal): %s",
            exc,
            exc_info=True,
        )

    # ── Register repos in DI (punq only) ──────────────────────────────────

    repos_map = {
        BookRepo: result.book_repo,
        AuthorRepo: result.author_repo,
        AdminRepo: result.admin_repo,
        DailyQueueRepo: result.daily_queue_repo,
        CategoryRepo: result.category_repo,
        TenantRepo: result.tenant_repo,
        BookRequestRepo: result.request_repo,
        AuditRepo: result.audit_repo,
        LibraryRepo: result.library_repo,
        IngestionJobRepo: result.ingestion_job_repo,
        ApiKeyRepo: result.api_key_repo,
    }

    for port_cls, impl in repos_map.items():
        _di.register_instance(port_cls, impl)

    logger.info("[Bootstrap] Repositories wired (%d registered).", len(repos_map))
    return result
