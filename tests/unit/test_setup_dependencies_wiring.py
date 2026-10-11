"""Regression test: setup_dependencies wiring order.

Verifies that every variable in setup_dependencies is assigned before use,
preventing UnboundLocalError crashes like the one that affected
categorization_service (used at line ~890 but assigned at line ~955 in the
original code).  This test actually *executes* the wiring function so that
future ordering bugs are caught at CI time, not in production.
"""

from __future__ import annotations

import os

os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-for-wiring-test-12345")
os.environ.setdefault("ADMIN_ID", "1")
os.environ.setdefault("GROQ_API_KEY", "sk-test-groq")
os.environ.setdefault("GEMINI_API_KEY", "sk-test-gemini")
os.environ.setdefault("STORAGE_BACKEND", "local")
os.environ.setdefault("TEST_DATABASE_URL", os.environ.get("TEST_DATABASE_URL", ""))
os.environ.setdefault("REDIS_URL", os.environ.get("REDIS_URL", "redis://localhost:6379/0"))

import pytest

from infrastructure.bootstrap import FakeBot, setup_dependencies


@pytest.mark.asyncio
async def test_setup_dependencies_completes_wiring() -> None:
    """setup_dependencies must reach completion without UnboundLocalError.

    This guards against the class of bug where a variable is used before
    it is assigned in the wiring function (categorization_service being
    the canonical example).  Any future addition that adds a variable
    reference before its assignment will cause this test to fail.
    """
    bot = FakeBot()
    try:
        await setup_dependencies(bot)
    except (ConnectionError, OSError, Exception) as exc:
        if "connect" in str(exc).lower() or "database" in str(exc).lower() or "redis" in str(exc).lower():
            pytest.skip(f"Requires live database and Redis: {exc}")
        raise
    assert hasattr(bot, "_di_container")
    from infrastructure.bootstrap import teardown_dependencies

    await teardown_dependencies(bot)
