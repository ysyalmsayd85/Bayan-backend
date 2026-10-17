"""Regression tests for two production adapter bugs seen in the Railway logs.

1. ``BackupAdapter`` (``infrastructure/adapters/backup_adapter.py``) kept the
   DSN query string attached to the database name, so ``pg_dump`` died with
   ``invalid connection option "neondb?sslmode"`` on every cycle.
2. ``SqlalchemyUserAccountRepo.get_pending_deletion_users`` bound a
   timezone-aware cutoff against the naive ``deleted_at`` column, making
   asyncpg raise ``can't subtract offset-naive and offset-aware datetimes`` so
   the account-purge job never purged anything.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest

from infrastructure.adapters.backup_adapter import BackupAdapter
from infrastructure.adapters.sqlalchemy_user_account_repo import (
    SqlalchemyUserAccountRepo,
)


class TestBackupAdapterDsnParsing:
    def _adapter(self, tmp_path: Any, database_url: str) -> BackupAdapter:
        return BackupAdapter(backup_dir=str(tmp_path), database_url=database_url)

    def test_neon_dsn_keeps_query_out_of_database_name(self, tmp_path: Any) -> None:
        adapter = self._adapter(
            tmp_path,
            "postgresql://user:p%40ss@ep-x.eu-central-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require",
        )
        assert adapter._db_host == "ep-x.eu-central-1.aws.neon.tech"
        assert adapter._db_port == "5432"
        assert adapter._db_user == "user"
        assert adapter._db_password == "p@ss"  # decoded from %40
        assert adapter._db_name == "neondb"

    def test_sslmode_forwarded_via_env_not_dbname(self, tmp_path: Any) -> None:
        adapter = self._adapter(
            tmp_path,
            "postgresql://u:p@neon.example/neondb?sslmode=require",
        )
        assert adapter._db_name == "neondb"
        assert adapter._connection_env()["PGSSLMODE"] == "require"

    def test_asyncpg_ssl_param_is_normalised(self, tmp_path: Any) -> None:
        adapter = self._adapter(
            tmp_path,
            "postgresql+asyncpg://u:p@neon.example:6543/neondb?ssl=require",
        )
        assert adapter._db_name == "neondb"
        assert adapter._db_port == "6543"
        assert adapter._connection_env()["PGSSLMODE"] == "require"

    def test_boolean_ssl_param_maps_to_require(self, tmp_path: Any) -> None:
        adapter = self._adapter(tmp_path, "postgresql://u:p@host/neondb?ssl=true")
        assert adapter._connection_env()["PGSSLMODE"] == "require"

    def test_no_database_name_is_rejected(self, tmp_path: Any) -> None:
        with pytest.raises(ValueError, match="no database name"):
            self._adapter(tmp_path, "postgresql://u:p@host:5432")


class _FakeResult:
    def scalars(self) -> _FakeResult:
        return self

    def all(self) -> list[Any]:
        return []


class _FakeSession:
    def __init__(self) -> None:
        self.statement: Any = None

    async def __aenter__(self) -> _FakeSession:
        return self

    async def __aexit__(self, *exc: object) -> bool:
        return False

    async def execute(self, stmt: Any) -> _FakeResult:
        self.statement = stmt
        return _FakeResult()


class TestPendingDeletionCutoff:
    async def test_cutoff_bound_to_naive_column_is_naive(self) -> None:
        session = _FakeSession()
        repo = SqlalchemyUserAccountRepo(lambda: session)  # type: ignore[arg-type]

        result = await repo.get_pending_deletion_users(older_than_days=30)

        assert result.is_ok()
        params = session.statement.compile().params
        cutoffs = [v for v in params.values() if isinstance(v, datetime)]
        assert cutoffs, "expected a bound datetime cutoff"
        assert all(value.tzinfo is None for value in cutoffs)
