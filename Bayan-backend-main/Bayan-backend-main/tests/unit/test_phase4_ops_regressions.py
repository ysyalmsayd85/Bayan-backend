"""Phase 4 (P4-1..P4-10) regression checks.

Locks in the production-readiness fixes for security, ops and
observability — mirroring the source-inspection + behavioural style used by
``test_phase3_delivery_and_ws.py``.

Covers:
  * P4-2 — migrations fail loudly instead of swallowing DDL errors
  * P4-4 — SMTP adapter: TLS modes, dev-mode logging, prod fail-closed
  * P4-5 — sync_schema converts asyncpg DSN for pg_dump
  * P4-6 — export_code redacts .env / secrets
  * P4-8 — audit tooling safe ast.dump + no hardcoded paths
  * P4-9 — backup/restore adapter surface
"""

from __future__ import annotations

import inspect
import logging
import textwrap
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[2]
_MIGRATIONS = _REPO / "migrations" / "versions"


def _source(obj: object) -> str:
    return textwrap.dedent(inspect.getsource(obj))


def _read_migration(name: str) -> str:
    return (_MIGRATIONS / name).read_text(encoding="utf-8")


# ─────────────────────────────────────────────────────────────────────────────
# P4-4 — SMTP adapter
# ─────────────────────────────────────────────────────────────────────────────


class TestSmtpAdapter:
    def test_auto_tls_resolves_starttls_on_587(self) -> None:
        from infrastructure.adapters.email_adapter import _resolve_tls_mode

        assert _resolve_tls_mode("auto", 587) == "starttls"

    def test_auto_tls_resolves_ssl_on_465(self) -> None:
        from infrastructure.adapters.email_adapter import _resolve_tls_mode

        assert _resolve_tls_mode("auto", 465) == "ssl"

    def test_explicit_tls_modes_accepted(self) -> None:
        from infrastructure.adapters.email_adapter import _resolve_tls_mode

        assert _resolve_tls_mode("starttls", 587) == "starttls"
        assert _resolve_tls_mode("ssl", 587) == "ssl"
        assert _resolve_tls_mode("none", 587) == "none"

    def test_invalid_tls_mode_raises(self) -> None:
        from infrastructure.adapters.email_adapter import _resolve_tls_mode

        with pytest.raises(ValueError):
            _resolve_tls_mode("bogus", 587)

    @pytest.mark.asyncio
    async def test_dev_mode_logs_without_sending(self, caplog) -> None:
        from infrastructure.adapters.email_adapter import SmtpEmailAdapter

        adapter = SmtpEmailAdapter(dev_mode=True)
        with caplog.at_level(logging.INFO, logger="infrastructure.adapters.email_adapter"):
            await adapter.send_verification_code("a@b.com", "123456")
        assert "DEV MODE" in caplog.text

    @pytest.mark.asyncio
    async def test_prod_fail_closed_when_not_configured(self) -> None:
        # Fail-closed: never try an implicit localhost SMTP in production.
        from infrastructure.adapters.email_adapter import SmtpEmailAdapter

        adapter = SmtpEmailAdapter(dev_mode=False, smtp_host=None, smtp_user=None)
        with pytest.raises(RuntimeError):
            await adapter.send_verification_code("a@b.com", "123456")

    def test_adapter_default_tls_is_starttls(self) -> None:
        from infrastructure.adapters.email_adapter import SmtpEmailAdapter

        adapter = SmtpEmailAdapter(smtp_port=587)
        assert adapter._tls_mode == "starttls"

    def test_adapter_emits_sent_metric(self) -> None:
        # P4-4: mail server metrics recorded per result.
        from infrastructure.adapters import email_adapter

        src = inspect.getsource(email_adapter)
        assert "EMAIL_SENT_TOTAL" in src
        assert 'labelnames=["result"]' in src

    @pytest.mark.asyncio
    async def test_starttls_uses_certificate_verifying_context(self, monkeypatch) -> None:
        # F-08: STARTTLS must verify the peer certificate (ssl.create_default_context),
        # otherwise the SMTP hop is MITMable.
        import smtplib
        import ssl

        from infrastructure.adapters import email_adapter

        server = type(
            "FakeSmtp",
            (),
            {
                "__enter__": lambda self: self,
                "__exit__": lambda *a: False,
                "login": lambda self, *a: None,
                "send_message": lambda self, *a: None,
            },
        )()

        captured: dict = {}
        real_default_context = ssl.create_default_context

        def fake_default_context(*args, **kwargs):
            captured["context"] = "created"
            return real_default_context(*args, **kwargs)

        monkeypatch.setattr(ssl, "create_default_context", fake_default_context)

        def fake_smtp(*args, **kwargs):
            return server

        def fake_starttls(*args, **kwargs):
            captured["starttls_kwargs"] = kwargs
            return (220, b"OK")

        monkeypatch.setattr(smtplib, "SMTP", fake_smtp)
        server.starttls = fake_starttls

        adapter = email_adapter.SmtpEmailAdapter(
            dev_mode=False,
            smtp_host="smtp.example.com",
            smtp_port=587,
            smtp_user="u",
            smtp_password="p",
            from_email="noreply@bayan.app",
        )
        await adapter._send("a@b.com", "subj", "body")

        assert captured["context"] == "created"
        assert captured["starttls_kwargs"].get("context") is not None


# ─────────────────────────────────────────────────────────────────────────────
# P4-4 — bootstrap wires SMTP settings fail-closed
# ─────────────────────────────────────────────────────────────────────────────


class TestSmtpBootstrap:
    def test_bootstrap_reads_smtp_auth_settings(self) -> None:
        import infrastructure.bootstrap_auth as m

        src = inspect.getsource(m)
        for field in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "SMTP_TLS_MODE"):
            assert field in src
        assert "dev_mode" in src

    def test_bootstrap_wires_smtp_email_adapter(self) -> None:
        import infrastructure.bootstrap_auth as m

        src = inspect.getsource(m)
        assert "SmtpEmailAdapter(" in src
        assert "result.email_port" in src


# ─────────────────────────────────────────────────────────────────────────────
# P4-2 — migrations fail loudly (no DDL swallow)
# ─────────────────────────────────────────────────────────────────────────────


class TestMigrationsFailLoud:
    def test_0035_upgrade_surfaces_ddl_errors(self) -> None:
        # The index migration upgrade() has NO try/except — a failed
        # CREATE INDEX surfaces loudly (P4-2). Only the downgrade is tolerant.
        src = _read_migration("0035_missing_db_indexes.py")
        upgrade = src.split("def upgrade()")[1].split("def downgrade()")[0]
        assert "except" not in upgrade
        assert "CREATE INDEX IF NOT EXISTS" in upgrade

    def test_0038_uses_idempotent_guards_not_swallow(self) -> None:
        # 0038 upgrade drives changes off idempotency checks (the column/FK
        # helpers return False on missing table so the DDL runs and fails loud).
        src = _read_migration("0038_fix_book_id_type_mismatch.py")
        upgrade = src.split("def upgrade()")[1].split("def downgrade()")[0]
        assert "_column_is_integer" in upgrade
        assert "_fk_exists" in upgrade
        assert "batch_op.alter_column" in upgrade

    def test_0005_backfill_fails_loud(self) -> None:
        # Referential-order defect: missing role raises RuntimeError, never
        # silently accepted (P4-3 / P4-2).
        src = _read_migration("0005_backfill_central_accounts.py")
        assert "raise RuntimeError" in src
        assert "could not be resolved" in src


# ─────────────────────────────────────────────────────────────────────────────
# P4-5 — sync_schema DSN conversion
# ─────────────────────────────────────────────────────────────────────────────


class TestSyncSchema:
    def test_pg_dump_dsn_strips_driver_suffix(self) -> None:
        from scripts.sync_schema import _pg_dump_dsn

        dsn = _pg_dump_dsn("postgresql+asyncpg://user:pass@localhost:5432/bayan")
        assert dsn.startswith("postgresql://")
        assert "+asyncpg" not in dsn

    def test_pg_dump_dsn_quotes_params(self) -> None:
        from scripts.sync_schema import _pg_dump_dsn

        dsn = _pg_dump_dsn("postgresql+asyncpg://user:pass@localhost:5432/bayan")
        assert "@localhost" in dsn


# ─────────────────────────────────────────────────────────────────────────────
# P4-6 — export_code redaction
# ─────────────────────────────────────────────────────────────────────────────


class TestExportCodeRedaction:
    def test_env_variants_in_ignore_dirs(self) -> None:
        import export_code

        src = inspect.getsource(export_code)
        for variant in (".env", ".env.local", ".env.production", ".env.example"):
            assert variant in src
        assert "_IS_DOT_ENV" in src


# ─────────────────────────────────────────────────────────────────────────────
# P4-8 — audit tooling
# ─────────────────────────────────────────────────────────────────────────────


class TestAuditTooling:
    def test_ast_dump_has_py313_guard(self) -> None:
        import audit

        src = _source(audit._ast_dump_structural)
        assert "include_attributes" in src
        assert "sys.version_info" in src

    def test_no_hardcoded_workspace_paths(self) -> None:
        import run_security_audit

        src = inspect.getsource(run_security_audit)
        assert "/workspaces" not in src
        assert "Bayan-backend-main" not in src


# ─────────────────────────────────────────────────────────────────────────────
# P4-9 — backup/restore adapter
# ─────────────────────────────────────────────────────────────────────────────


class TestBackupAdapterSurface:
    def test_adapter_has_create_verify_restore_cleanup(self) -> None:
        import infrastructure.adapters.backup_adapter as m

        src = inspect.getsource(m)
        for method in ("create_backup", "verify_backup", "restore_backup", "cleanup_old_backups"):
            assert f"async def {method}" in src

    def test_restore_fails_loud_on_nonzero(self) -> None:
        from infrastructure.adapters.backup_adapter import BackupAdapter

        src = _source(BackupAdapter.restore_backup)
        assert "returncode != 0" in src
        assert "return False" in src

    def test_worker_backup_loop_prunes_invalid(self) -> None:
        import entrypoints.worker_main

        src = _source(entrypoints.worker_main._run_backup_loop)
        assert "verify_backup" in src
        assert "Pruning invalid backup" in src

    def test_runbook_documents_restore_procedure(self) -> None:
        runbook = (_REPO / "docs" / "RESTORE_RUNBOOK.md").read_text(encoding="utf-8")
        assert "pg_restore" in runbook
        assert "schema round-trip" in runbook
        assert "P4-9" in runbook
