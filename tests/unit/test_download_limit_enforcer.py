"""Unit tests for DownloadLimitEnforcer (P1-3) — per-user sliding window."""

from __future__ import annotations

import pytest

from application.services.download_limit_enforcer import DownloadLimitEnforcer
from shared.ids import UserId, mk_user_id


async def test_allows_up_to_limit() -> None:
    enforcer = DownloadLimitEnforcer(max_downloads=3, window_seconds=60)
    assert await enforcer.try_consume(UserId(mk_user_id())) is True
    assert await enforcer.try_consume(UserId(mk_user_id())) is True
    assert await enforcer.try_consume(UserId(mk_user_id())) is True


async def test_rejects_over_limit() -> None:
    user = UserId(mk_user_id())
    enforcer = DownloadLimitEnforcer(max_downloads=2, window_seconds=60)
    assert await enforcer.try_consume(user) is True
    assert await enforcer.try_consume(user) is True
    assert await enforcer.try_consume(user) is False


async def test_users_are_isolated() -> None:
    enforcer = DownloadLimitEnforcer(max_downloads=1, window_seconds=60)
    a = UserId(mk_user_id())
    b = UserId(mk_user_id())
    assert await enforcer.try_consume(a) is True
    assert await enforcer.try_consume(a) is False
    assert await enforcer.try_consume(b) is True


async def test_usage_reports_count() -> None:
    user = UserId(mk_user_id())
    enforcer = DownloadLimitEnforcer(max_downloads=5, window_seconds=60)
    assert await enforcer.usage(user) == 0
    await enforcer.try_consume(user)
    await enforcer.try_consume(user)
    assert await enforcer.usage(user) == 2


def test_validation() -> None:
    with pytest.raises(ValueError):
        DownloadLimitEnforcer(max_downloads=0, window_seconds=60)
    with pytest.raises(ValueError):
        DownloadLimitEnforcer(max_downloads=1, window_seconds=0)
