"""Tests for infrastructure/jobs/ — background auth job loop modules.

BAYAN AUTH MIGRATION — Phase 12
"""

from __future__ import annotations

from infrastructure.jobs.account_purge_job import shutdown_is_set
from infrastructure.jobs.provider_refresh_job import shutdown_is_set as provider_shutdown
from infrastructure.jobs.session_cleanup_job import shutdown_is_set as session_shutdown


class TestAccountPurgeJob:
    """Basic tests for account purge job signals and loop structure."""

    def test_shutdown_not_set_initially(self) -> None:
        assert shutdown_is_set() is False

    def test_modules_have_install_signal_handlers(self) -> None:
        import asyncio

        from infrastructure.jobs.account_purge_job import install_signal_handlers

        loop = asyncio.new_event_loop()
        try:
            install_signal_handlers(loop)
        finally:
            loop.close()


class TestProviderRefreshJob:
    def test_shutdown_not_set_initially(self) -> None:
        assert provider_shutdown() is False


class TestSessionCleanupJob:
    def test_shutdown_not_set_initially(self) -> None:
        assert session_shutdown() is False
