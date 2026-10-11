"""A4 remediation: honor notification preferences at delivery.

Verifies ``RedisStreamNotificationDispatcher`` consults each recipient's
``notification_preferences`` before enqueuing and drops intents whose
notification type the recipient has disabled (opt-out model: no preference
row means the channel is enabled).
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from application.use_cases.notify_user_use_case import NotificationIntent
from domain.entities.notification import NotificationPreference
from infrastructure.adapters.redis_stream_dispatcher import RedisStreamNotificationDispatcher
from shared.ids import BookId, UserId

pytestmark = pytest.mark.asyncio


def _make_intent(
    user_id: int,
    notification_type: str = "book_available",
    tenant_id: str | None = "tenant-a",
) -> NotificationIntent:
    return NotificationIntent(
        user_id=UserId(str(user_id)),
        book_id=BookId(99999),
        title="Test Book",
        author="Test Author",
        file_url="https://example.com/test.pdf",
        legacy_file_id=None,
        requested_lang="ar",
        found_lang="ar",
        tenant_id=tenant_id,
        notification_type=notification_type,
    )


def _mock_session_factory() -> MagicMock:
    mock_session = AsyncMock()
    mock_session.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=None)))
    mock_session.add = MagicMock()
    mock_session.commit = AsyncMock()
    cm = AsyncMock()
    cm.__aenter__.return_value = mock_session
    return MagicMock(return_value=cm)


def _dispatcher(
    redis: AsyncMock,
    preferences_by_user: dict[str, list[NotificationPreference]],
) -> RedisStreamNotificationDispatcher:
    notification_repo = MagicMock()

    async def fake_get_preferences(user_id: UserId):
        pref_result = MagicMock()
        prefs = preferences_by_user.get(str(user_id), [])
        pref_result.is_err.return_value = False
        pref_result.unwrap.return_value = prefs
        return pref_result

    notification_repo.get_preferences = fake_get_preferences
    return RedisStreamNotificationDispatcher(
        redis=redis,
        session_factory=_mock_session_factory(),
        notification_repo=notification_repo,
    )


class TestPreferenceFilter:
    async def test_disabled_type_is_not_dispatched(self) -> None:
        """A user who disabled 'book_available' must receive nothing."""
        redis = AsyncMock()
        dispatcher = _dispatcher(
            redis,
            preferences_by_user={
                "1": [NotificationPreference(user_id=UserId("1"), type="book_available", enabled=False)],
            },
        )

        result = await dispatcher.dispatch([_make_intent(user_id=1)])

        assert result.is_ok()
        assert redis.xadd.call_count == 0

    async def test_enabled_type_is_dispatched(self) -> None:
        """An explicit enabled preference row still delivers."""
        redis = AsyncMock()
        dispatcher = _dispatcher(
            redis,
            preferences_by_user={
                "1": [NotificationPreference(user_id=UserId("1"), type="book_available", enabled=True)],
            },
        )

        result = await dispatcher.dispatch([_make_intent(user_id=1)])

        assert result.is_ok()
        assert redis.xadd.call_count == 1

    async def test_missing_preference_defaults_to_enabled(self) -> None:
        """Users with no preference rows are not opted out implicitly."""
        redis = AsyncMock()
        dispatcher = _dispatcher(redis, preferences_by_user={})

        result = await dispatcher.dispatch([_make_intent(user_id=1)])

        assert result.is_ok()
        assert redis.xadd.call_count == 1

    async def test_filter_is_per_user_and_per_type(self) -> None:
        """Only the opted-out recipients/types are skipped."""
        redis = AsyncMock()
        dispatcher = _dispatcher(
            redis,
            preferences_by_user={
                "1": [NotificationPreference(user_id=UserId("1"), type="review", enabled=False)],
            },
        )

        book_available = _make_intent(user_id=1, notification_type="book_available")
        review_disabled = _make_intent(user_id=1, notification_type="review")
        other_user = _make_intent(user_id=2, notification_type="review")

        result = await dispatcher.dispatch([book_available, review_disabled, other_user])

        assert result.is_ok()
        assert redis.xadd.call_count == 2

    async def test_skipped_intent_does_not_write_inapp_notification(self) -> None:
        """Skips must not produce an in-app NotificationModel row either."""
        redis = AsyncMock()
        mock_session_factory = _mock_session_factory()
        notification_repo = MagicMock()

        async def fake_get_preferences(user_id: UserId):
            pref_result = MagicMock()
            pref_result.is_err.return_value = False
            pref_result.unwrap.return_value = [
                NotificationPreference(user_id=UserId(str(user_id)), type="book_available", enabled=False)
            ]
            return pref_result

        notification_repo.get_preferences = fake_get_preferences
        dispatcher = RedisStreamNotificationDispatcher(
            redis=redis,
            session_factory=mock_session_factory,
            notification_repo=notification_repo,
        )

        result = await dispatcher.dispatch([_make_intent(user_id=7)])

        assert result.is_ok()
        added_rows = [c.args[0] for c in mock_session_factory.return_value.__aenter__.return_value.add.call_args_list]
        assert added_rows == []

    async def test_preference_lookup_failure_defaults_to_enabled(self) -> None:
        """A repo error must not silently drop deliveries for everyone."""
        redis = AsyncMock()
        notification_repo = MagicMock()

        async def broken_get_preferences(user_id: UserId):
            pref_result = MagicMock()
            pref_result.is_err.return_value = True
            return pref_result

        notification_repo.get_preferences = broken_get_preferences
        dispatcher = RedisStreamNotificationDispatcher(
            redis=redis,
            session_factory=_mock_session_factory(),
            notification_repo=notification_repo,
        )

        result = await dispatcher.dispatch([_make_intent(user_id=1)])

        assert result.is_ok()
        assert redis.xadd.call_count == 1
