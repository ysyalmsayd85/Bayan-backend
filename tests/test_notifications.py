"""Integration tests for notification repo and use cases."""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator

import pytest
import pytest_asyncio
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import async_sessionmaker

from application.use_cases.notifications.delete_notification_uc import (
    DeleteNotificationInput,
    DeleteNotificationUseCase,
)
from application.use_cases.notifications.get_preferences_uc import (
    GetNotificationPreferencesInput,
    GetNotificationPreferencesUseCase,
)
from application.use_cases.notifications.list_notifications_uc import (
    ListNotificationsInput,
    ListNotificationsUseCase,
)
from application.use_cases.notifications.mark_all_notifications_read_uc import (
    MarkAllNotificationsReadInput,
    MarkAllNotificationsReadUseCase,
)
from application.use_cases.notifications.mark_notification_read_uc import (
    MarkNotificationReadInput,
    MarkNotificationReadUseCase,
)
from application.use_cases.notifications.update_preferences_uc import (
    UpdateNotificationPreferenceUseCase,
    UpdatePreferenceInput,
)
from domain.entities.notification import Notification, NotificationPreference
from infrastructure.adapters.sqlalchemy_notification_repo import SqlalchemyNotificationRepo
from infrastructure.database.auth_models_user import UserAccountModel
from shared.errors import AppError
from shared.ids import UserId, mk_user_id
from shared.result import Err, Ok


@pytest_asyncio.fixture(autouse=True)
async def requires_db(session_factory: async_sessionmaker | None) -> AsyncGenerator[None, None]:
    if session_factory is None:
        pytest.skip("Database not available — integration tests skipped")
    yield


@pytest_asyncio.fixture
async def repo(session_factory: async_sessionmaker) -> SqlalchemyNotificationRepo:
    return SqlalchemyNotificationRepo(session_factory)


@pytest_asyncio.fixture
async def user_id(session_factory: async_sessionmaker) -> AsyncGenerator[UserId, None]:
    uid = mk_user_id()
    async with session_factory() as session:
        session.add(UserAccountModel(id=str(uid)))
        await session.commit()
    yield uid
    async with session_factory() as session:
        await session.execute(delete(UserAccountModel).where(UserAccountModel.id == str(uid)))
        await session.commit()


@pytest_asyncio.fixture
async def sample_notification(user_id: UserId, repo: SqlalchemyNotificationRepo) -> Notification:
    notif = Notification(
        id=uuid.uuid4().hex,
        user_id=user_id,
        type="book_available",
        title="Test Book",
        body="Test book is now available",
        payload={"book_id": "123"},
    )
    result = await repo.create(notif)
    assert isinstance(result, Ok)
    return result.unwrap()


class TestSqlalchemyNotificationRepo:
    async def test_create_notification(self, repo: SqlalchemyNotificationRepo, user_id: UserId) -> None:
        notif = Notification(
            id=uuid.uuid4().hex,
            user_id=user_id,
            type="test",
            title="Test",
        )
        result = await repo.create(notif)
        assert isinstance(result, Ok)
        assert result.unwrap().id == notif.id

    async def test_list_by_user(
        self, repo: SqlalchemyNotificationRepo, user_id: UserId, sample_notification: Notification
    ) -> None:
        result = await repo.list_by_user(user_id)
        assert isinstance(result, Ok)
        assert len(result.unwrap()) >= 1

    async def test_unread_count(
        self, repo: SqlalchemyNotificationRepo, user_id: UserId, sample_notification: Notification
    ) -> None:
        result = await repo.unread_count(user_id)
        assert isinstance(result, Ok)
        assert result.unwrap() >= 1

    async def test_mark_read(
        self, repo: SqlalchemyNotificationRepo, user_id: UserId, sample_notification: Notification
    ) -> None:
        result = await repo.mark_read(sample_notification.id, user_id)
        assert isinstance(result, Ok)
        unread = await repo.unread_count(user_id)
        assert isinstance(unread, Ok)
        assert unread.unwrap() == 0

    async def test_mark_all_read(self, repo: SqlalchemyNotificationRepo, user_id: UserId) -> None:
        for i in range(3):
            notif = Notification(
                id=uuid.uuid4().hex,
                user_id=user_id,
                type="test",
                title=f"Test {i}",
            )
            await repo.create(notif)
        result = await repo.mark_all_read(user_id)
        assert isinstance(result, Ok)
        unread = await repo.unread_count(user_id)
        assert isinstance(unread, Ok)
        assert unread.unwrap() == 0

    async def test_delete(
        self, repo: SqlalchemyNotificationRepo, user_id: UserId, sample_notification: Notification
    ) -> None:
        delete_result = await repo.delete(sample_notification.id, user_id)
        assert isinstance(delete_result, Ok)
        get_result = await repo.get_by_id(sample_notification.id)
        assert isinstance(get_result, Err)

    async def test_delete_wrong_user_returns_not_found(
        self, repo: SqlalchemyNotificationRepo, sample_notification: Notification
    ) -> None:
        other_user = mk_user_id()
        result = await repo.delete(sample_notification.id, other_user)
        assert isinstance(result, Err)
        assert result.unwrap_err() == AppError.NOT_FOUND

    async def test_get_preferences_default_empty(self, repo: SqlalchemyNotificationRepo, user_id: UserId) -> None:
        result = await repo.get_preferences(user_id)
        assert isinstance(result, Ok)
        assert result.unwrap() == []

    async def test_update_preference(self, repo: SqlalchemyNotificationRepo, user_id: UserId) -> None:
        pref = NotificationPreference(user_id=user_id, type="book_available", enabled=False)
        result = await repo.update_preference(pref)
        assert isinstance(result, Ok)
        assert result.unwrap().enabled is False

        prefs_result = await repo.get_preferences(user_id)
        assert isinstance(prefs_result, Ok)
        assert len(prefs_result.unwrap()) == 1
        assert prefs_result.unwrap()[0].enabled is False

    async def test_count_by_user(self, repo: SqlalchemyNotificationRepo, user_id: UserId) -> None:
        result = await repo.count_by_user(user_id)
        assert isinstance(result, Ok)
        before = result.unwrap()
        notif = Notification(id=uuid.uuid4().hex, user_id=user_id, type="test", title="T")
        await repo.create(notif)
        result = await repo.count_by_user(user_id)
        assert isinstance(result, Ok)
        assert result.unwrap() == before + 1


class TestNotificationUseCases:
    async def test_list_notifications_uc(
        self,
        repo: SqlalchemyNotificationRepo,
        user_id: UserId,
        sample_notification: Notification,
    ) -> None:
        uc = ListNotificationsUseCase(notification_repo=repo)
        result = await uc(ListNotificationsInput(user_id=user_id))
        assert isinstance(result, Ok)
        assert result.unwrap().total >= 1
        assert result.unwrap().unread >= 1

    async def test_mark_read_uc(
        self,
        repo: SqlalchemyNotificationRepo,
        user_id: UserId,
        sample_notification: Notification,
    ) -> None:
        uc = MarkNotificationReadUseCase(notification_repo=repo)
        result = await uc(
            MarkNotificationReadInput(
                notification_id=sample_notification.id,
                user_id=user_id,
            )
        )
        assert isinstance(result, Ok)

    async def test_mark_all_read_uc(
        self,
        repo: SqlalchemyNotificationRepo,
        user_id: UserId,
    ) -> None:
        for i in range(2):
            notif = Notification(
                id=uuid.uuid4().hex,
                user_id=user_id,
                type="test",
                title=f"T{i}",
            )
            await repo.create(notif)
        uc = MarkAllNotificationsReadUseCase(notification_repo=repo)
        result = await uc(MarkAllNotificationsReadInput(user_id=user_id))
        assert isinstance(result, Ok)
        assert result.unwrap().updated == 2

    async def test_delete_uc(
        self,
        repo: SqlalchemyNotificationRepo,
        user_id: UserId,
        sample_notification: Notification,
    ) -> None:
        uc = DeleteNotificationUseCase(notification_repo=repo)
        result = await uc(
            DeleteNotificationInput(
                notification_id=sample_notification.id,
                user_id=user_id,
            )
        )
        assert isinstance(result, Ok)

    async def test_delete_wrong_user_uc(
        self,
        repo: SqlalchemyNotificationRepo,
        sample_notification: Notification,
    ) -> None:
        uc = DeleteNotificationUseCase(notification_repo=repo)
        result = await uc(
            DeleteNotificationInput(
                notification_id=sample_notification.id,
                user_id=mk_user_id(),
            )
        )
        assert isinstance(result, Err)

    async def test_get_preferences_uc(
        self,
        repo: SqlalchemyNotificationRepo,
        user_id: UserId,
    ) -> None:
        uc = GetNotificationPreferencesUseCase(notification_repo=repo)
        result = await uc(GetNotificationPreferencesInput(user_id=user_id))
        assert isinstance(result, Ok)
        assert result.unwrap().preferences == []

    async def test_update_preferences_uc(
        self,
        repo: SqlalchemyNotificationRepo,
        user_id: UserId,
    ) -> None:
        uc = UpdateNotificationPreferenceUseCase(notification_repo=repo)
        result = await uc(
            UpdatePreferenceInput(
                user_id=user_id,
                type="book_available",
                enabled=False,
            )
        )
        assert isinstance(result, Ok)
        assert result.unwrap().enabled is False
