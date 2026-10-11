from __future__ import annotations

from datetime import UTC, datetime, timezone
from unittest.mock import AsyncMock

import pytest

from application.dto.chat_dto import (
    ArchiveConversationInput,
    ArchiveConversationOutput,
    CreateConversationInput,
    CreateConversationOutput,
    DeleteChatHistoryInput,
    DeleteChatHistoryOutput,
    DeleteConversationInput,
    DeleteConversationOutput,
    GetChatHistoryInput,
    GetChatHistoryOutput,
    ListConversationsInput,
    ListConversationsOutput,
    RenameConversationInput,
    RenameConversationOutput,
    TogglePinConversationInput,
    TogglePinConversationOutput,
)
from application.use_cases.chat.archive_conversation_uc import ArchiveConversationUseCase
from application.use_cases.chat.create_conversation_uc import CreateConversationUseCase
from application.use_cases.chat.delete_chat_history_uc import DeleteChatHistoryUseCase
from application.use_cases.chat.delete_conversation_uc import DeleteConversationUseCase
from application.use_cases.chat.get_chat_history_uc import GetChatHistoryUseCase
from application.use_cases.chat.list_conversations_uc import ListConversationsUseCase
from application.use_cases.chat.rename_conversation_uc import RenameConversationUseCase
from application.use_cases.chat.toggle_pin_conversation_uc import TogglePinConversationUseCase
from domain.entities.conversation import Conversation
from shared.errors import AppError
from shared.ids import ConversationId, UserId, mk_conversation_id
from shared.result import Err, Ok

pytestmark = pytest.mark.asyncio


# ── Module-level fixtures ─────────────────────────────────────────────


@pytest.fixture
def conv_repo() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def chat_repo() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def archive_uc(conv_repo: AsyncMock) -> ArchiveConversationUseCase:
    return ArchiveConversationUseCase(conversation_repo=conv_repo)


@pytest.fixture
def toggle_pin_uc(conv_repo: AsyncMock) -> TogglePinConversationUseCase:
    return TogglePinConversationUseCase(conversation_repo=conv_repo)


@pytest.fixture
def create_uc(conv_repo: AsyncMock) -> CreateConversationUseCase:
    return CreateConversationUseCase(conversation_repo=conv_repo)


@pytest.fixture
def delete_history_uc(chat_repo: AsyncMock) -> DeleteChatHistoryUseCase:
    return DeleteChatHistoryUseCase(chat_repo=chat_repo)


@pytest.fixture
def delete_conv_uc(conv_repo: AsyncMock, chat_repo: AsyncMock) -> DeleteConversationUseCase:
    return DeleteConversationUseCase(conversation_repo=conv_repo, chat_repo=chat_repo)


@pytest.fixture
def get_history_uc(chat_repo: AsyncMock) -> GetChatHistoryUseCase:
    return GetChatHistoryUseCase(chat_repo=chat_repo)


@pytest.fixture
def list_uc(conv_repo: AsyncMock) -> ListConversationsUseCase:
    return ListConversationsUseCase(conversation_repo=conv_repo)


@pytest.fixture
def rename_uc(conv_repo: AsyncMock) -> RenameConversationUseCase:
    return RenameConversationUseCase(conversation_repo=conv_repo)


# ── Helpers ───────────────────────────────────────────────────────────


def _make_conv(
    *,
    user_id: UserId,
    conv_id: ConversationId | None = None,
    title: str = "Test conversation",
    is_pinned: bool = False,
    is_archived: bool = False,
) -> Conversation:
    now = datetime.now(UTC)
    return Conversation(
        id=conv_id or mk_conversation_id(),
        user_id=user_id,
        title=title,
        is_pinned=is_pinned,
        is_archived=is_archived,
        created_at=now,
        updated_at=now,
    )


# ═══════════════════════════════════════════════════════════════════════
# ArchiveConversationUseCase
# ═══════════════════════════════════════════════════════════════════════


class TestArchiveConversation:
    async def test_archives_owned_conversation(
        self,
        archive_uc: ArchiveConversationUseCase,
        conv_repo: AsyncMock,
    ) -> None:
        user_id = UserId("user1")
        conv_id = mk_conversation_id()
        conv = _make_conv(user_id=user_id, conv_id=conv_id)
        archived = _make_conv(user_id=user_id, conv_id=conv_id, is_archived=True)
        conv_repo.get_by_id.return_value = Ok(conv)
        conv_repo.toggle_archive.return_value = Ok(archived)

        result = await archive_uc(ArchiveConversationInput(user_id=user_id, conversation_id=conv_id))

        assert result.is_ok()
        output = result.unwrap()
        assert isinstance(output, ArchiveConversationOutput)
        assert output.conversation.is_archived is True

    async def test_not_found(
        self,
        archive_uc: ArchiveConversationUseCase,
        conv_repo: AsyncMock,
    ) -> None:
        conv_repo.get_by_id.return_value = Ok(None)

        result = await archive_uc(ArchiveConversationInput(user_id=UserId("u1"), conversation_id=mk_conversation_id()))

        assert result.is_err()
        assert result.unwrap_err() is AppError.NOT_FOUND

    async def test_forbidden(
        self,
        archive_uc: ArchiveConversationUseCase,
        conv_repo: AsyncMock,
    ) -> None:
        conv_id = mk_conversation_id()
        conv = _make_conv(user_id=UserId("owner"), conv_id=conv_id)
        conv_repo.get_by_id.return_value = Ok(conv)

        result = await archive_uc(ArchiveConversationInput(user_id=UserId("other"), conversation_id=conv_id))

        assert result.is_err()
        assert result.unwrap_err() is AppError.FORBIDDEN

    async def test_repo_error_on_get(
        self,
        archive_uc: ArchiveConversationUseCase,
        conv_repo: AsyncMock,
    ) -> None:
        conv_repo.get_by_id.return_value = Err(AppError.INTERNAL)

        result = await archive_uc(ArchiveConversationInput(user_id=UserId("u1"), conversation_id=mk_conversation_id()))

        assert result.is_err()
        assert result.unwrap_err() is AppError.INTERNAL

    async def test_repo_error_on_toggle(
        self,
        archive_uc: ArchiveConversationUseCase,
        conv_repo: AsyncMock,
    ) -> None:
        user_id = UserId("u1")
        conv_id = mk_conversation_id()
        conv = _make_conv(user_id=user_id, conv_id=conv_id)
        conv_repo.get_by_id.return_value = Ok(conv)
        conv_repo.toggle_archive.return_value = Err(AppError.UNAVAILABLE)

        result = await archive_uc(ArchiveConversationInput(user_id=user_id, conversation_id=conv_id))

        assert result.is_err()
        assert result.unwrap_err() is AppError.UNAVAILABLE


# ═══════════════════════════════════════════════════════════════════════
# TogglePinConversationUseCase
# ═══════════════════════════════════════════════════════════════════════


class TestTogglePinConversation:
    async def test_toggles_pin_on_owned_conversation(
        self,
        toggle_pin_uc: TogglePinConversationUseCase,
        conv_repo: AsyncMock,
    ) -> None:
        user_id = UserId("user1")
        conv_id = mk_conversation_id()
        conv = _make_conv(user_id=user_id, conv_id=conv_id, is_pinned=False)
        pinned = _make_conv(user_id=user_id, conv_id=conv_id, is_pinned=True)
        conv_repo.get_by_id.return_value = Ok(conv)
        conv_repo.toggle_pin.return_value = Ok(pinned)

        result = await toggle_pin_uc(TogglePinConversationInput(user_id=user_id, conversation_id=conv_id))

        assert result.is_ok()
        output = result.unwrap()
        assert isinstance(output, TogglePinConversationOutput)
        assert output.conversation.is_pinned is True

    async def test_not_found(
        self,
        toggle_pin_uc: TogglePinConversationUseCase,
        conv_repo: AsyncMock,
    ) -> None:
        conv_repo.get_by_id.return_value = Ok(None)

        result = await toggle_pin_uc(
            TogglePinConversationInput(user_id=UserId("u1"), conversation_id=mk_conversation_id())
        )

        assert result.is_err()
        assert result.unwrap_err() is AppError.NOT_FOUND

    async def test_forbidden(
        self,
        toggle_pin_uc: TogglePinConversationUseCase,
        conv_repo: AsyncMock,
    ) -> None:
        conv_id = mk_conversation_id()
        conv = _make_conv(user_id=UserId("owner"), conv_id=conv_id)
        conv_repo.get_by_id.return_value = Ok(conv)

        result = await toggle_pin_uc(TogglePinConversationInput(user_id=UserId("other"), conversation_id=conv_id))

        assert result.is_err()
        assert result.unwrap_err() is AppError.FORBIDDEN

    async def test_repo_error_on_get(
        self,
        toggle_pin_uc: TogglePinConversationUseCase,
        conv_repo: AsyncMock,
    ) -> None:
        conv_repo.get_by_id.return_value = Err(AppError.INTERNAL)

        result = await toggle_pin_uc(
            TogglePinConversationInput(user_id=UserId("u1"), conversation_id=mk_conversation_id())
        )

        assert result.is_err()

    async def test_repo_error_on_toggle(
        self,
        toggle_pin_uc: TogglePinConversationUseCase,
        conv_repo: AsyncMock,
    ) -> None:
        user_id = UserId("u1")
        conv_id = mk_conversation_id()
        conv = _make_conv(user_id=user_id, conv_id=conv_id)
        conv_repo.get_by_id.return_value = Ok(conv)
        conv_repo.toggle_pin.return_value = Err(AppError.UNAVAILABLE)

        result = await toggle_pin_uc(TogglePinConversationInput(user_id=user_id, conversation_id=conv_id))

        assert result.is_err()


# ═══════════════════════════════════════════════════════════════════════
# CreateConversationUseCase
# ═══════════════════════════════════════════════════════════════════════


class TestCreateConversation:
    async def test_creates_conversation_with_default_title(
        self,
        create_uc: CreateConversationUseCase,
        conv_repo: AsyncMock,
    ) -> None:
        user_id = UserId("user1")
        conv = _make_conv(user_id=user_id, title="New conversation")
        conv_repo.create.return_value = Ok(conv)

        result = await create_uc(CreateConversationInput(user_id=user_id))

        assert result.is_ok()
        output = result.unwrap()
        assert isinstance(output, CreateConversationOutput)
        assert output.conversation.title == "New conversation"

    async def test_creates_conversation_with_custom_title(
        self,
        create_uc: CreateConversationUseCase,
        conv_repo: AsyncMock,
    ) -> None:
        user_id = UserId("user1")
        title = "Custom title"
        conv = _make_conv(user_id=user_id, title=title)
        conv_repo.create.return_value = Ok(conv)

        result = await create_uc(CreateConversationInput(user_id=user_id, title=title))

        assert result.is_ok()
        assert result.unwrap().conversation.title == title

    async def test_repo_error(
        self,
        create_uc: CreateConversationUseCase,
        conv_repo: AsyncMock,
    ) -> None:
        conv_repo.create.return_value = Err(AppError.UNAVAILABLE)

        result = await create_uc(CreateConversationInput(user_id=UserId("u1")))

        assert result.is_err()
        assert result.unwrap_err() is AppError.UNAVAILABLE


# ═══════════════════════════════════════════════════════════════════════
# DeleteChatHistoryUseCase
# ═══════════════════════════════════════════════════════════════════════


class TestDeleteChatHistory:
    async def test_deletes_all_history_for_user(
        self,
        delete_history_uc: DeleteChatHistoryUseCase,
        chat_repo: AsyncMock,
    ) -> None:
        user_id = UserId("user1")
        chat_repo.delete_by_user.return_value = Ok(12)

        result = await delete_history_uc(DeleteChatHistoryInput(user_id=user_id))

        assert result.is_ok()
        output = result.unwrap()
        assert isinstance(output, DeleteChatHistoryOutput)
        assert output.deleted_count == 12

    async def test_deletes_history_for_conversation(
        self,
        delete_history_uc: DeleteChatHistoryUseCase,
        chat_repo: AsyncMock,
    ) -> None:
        user_id = UserId("user1")
        conv_id = mk_conversation_id()
        chat_repo.delete_by_user.return_value = Ok(5)

        result = await delete_history_uc(DeleteChatHistoryInput(user_id=user_id, conversation_id=conv_id))

        assert result.is_ok()
        assert result.unwrap().deleted_count == 5
        chat_repo.delete_by_user.assert_called_once_with(user_id, conversation_id=conv_id)

    async def test_repo_error(
        self,
        delete_history_uc: DeleteChatHistoryUseCase,
        chat_repo: AsyncMock,
    ) -> None:
        chat_repo.delete_by_user.return_value = Err(AppError.INTERNAL)

        result = await delete_history_uc(DeleteChatHistoryInput(user_id=UserId("u1")))

        assert result.is_err()
        assert result.unwrap_err() is AppError.INTERNAL


# ═══════════════════════════════════════════════════════════════════════
# DeleteConversationUseCase
# ═══════════════════════════════════════════════════════════════════════


class TestDeleteConversation:
    async def test_deletes_owned_conversation(
        self,
        delete_conv_uc: DeleteConversationUseCase,
        conv_repo: AsyncMock,
        chat_repo: AsyncMock,
    ) -> None:
        user_id = UserId("user1")
        conv_id = mk_conversation_id()
        conv = _make_conv(user_id=user_id, conv_id=conv_id)
        conv_repo.get_by_id.return_value = Ok(conv)
        chat_repo.delete_by_user.return_value = Ok(3)
        conv_repo.delete.return_value = Ok(1)

        result = await delete_conv_uc(DeleteConversationInput(user_id=user_id, conversation_id=conv_id))

        assert result.is_ok()
        output = result.unwrap()
        assert isinstance(output, DeleteConversationOutput)
        assert output.deleted_count == 1

    async def test_not_found(
        self,
        delete_conv_uc: DeleteConversationUseCase,
        conv_repo: AsyncMock,
    ) -> None:
        conv_repo.get_by_id.return_value = Ok(None)

        result = await delete_conv_uc(
            DeleteConversationInput(user_id=UserId("u1"), conversation_id=mk_conversation_id())
        )

        assert result.is_err()
        assert result.unwrap_err() is AppError.NOT_FOUND

    async def test_forbidden(
        self,
        delete_conv_uc: DeleteConversationUseCase,
        conv_repo: AsyncMock,
    ) -> None:
        conv_id = mk_conversation_id()
        conv = _make_conv(user_id=UserId("owner"), conv_id=conv_id)
        conv_repo.get_by_id.return_value = Ok(conv)

        result = await delete_conv_uc(DeleteConversationInput(user_id=UserId("other"), conversation_id=conv_id))

        assert result.is_err()
        assert result.unwrap_err() is AppError.FORBIDDEN

    async def test_repo_error_on_get(
        self,
        delete_conv_uc: DeleteConversationUseCase,
        conv_repo: AsyncMock,
    ) -> None:
        conv_repo.get_by_id.return_value = Err(AppError.INTERNAL)

        result = await delete_conv_uc(
            DeleteConversationInput(user_id=UserId("u1"), conversation_id=mk_conversation_id())
        )

        assert result.is_err()

    async def test_repo_error_on_delete_messages(
        self,
        delete_conv_uc: DeleteConversationUseCase,
        conv_repo: AsyncMock,
        chat_repo: AsyncMock,
    ) -> None:
        user_id = UserId("u1")
        conv_id = mk_conversation_id()
        conv = _make_conv(user_id=user_id, conv_id=conv_id)
        conv_repo.get_by_id.return_value = Ok(conv)
        chat_repo.delete_by_user.return_value = Err(AppError.UNAVAILABLE)

        result = await delete_conv_uc(DeleteConversationInput(user_id=user_id, conversation_id=conv_id))

        assert result.is_err()

    async def test_repo_error_on_delete_conversation(
        self,
        delete_conv_uc: DeleteConversationUseCase,
        conv_repo: AsyncMock,
        chat_repo: AsyncMock,
    ) -> None:
        user_id = UserId("u1")
        conv_id = mk_conversation_id()
        conv = _make_conv(user_id=user_id, conv_id=conv_id)
        conv_repo.get_by_id.return_value = Ok(conv)
        chat_repo.delete_by_user.return_value = Ok(3)
        conv_repo.delete.return_value = Err(AppError.UNAVAILABLE)

        result = await delete_conv_uc(DeleteConversationInput(user_id=user_id, conversation_id=conv_id))

        assert result.is_err()


# ═══════════════════════════════════════════════════════════════════════
# GetChatHistoryUseCase
# ═══════════════════════════════════════════════════════════════════════


class TestGetChatHistory:
    async def test_gets_history_paginated(
        self,
        get_history_uc: GetChatHistoryUseCase,
        chat_repo: AsyncMock,
    ) -> None:
        user_id = UserId("user1")
        conv_id = mk_conversation_id()
        messages = [AsyncMock(), AsyncMock()]
        chat_repo.count_by_user.return_value = Ok(10)
        chat_repo.get_history.return_value = Ok(messages)

        result = await get_history_uc(
            GetChatHistoryInput(user_id=user_id, conversation_id=conv_id, page=1, page_size=5)
        )

        assert result.is_ok()
        output = result.unwrap()
        assert isinstance(output, GetChatHistoryOutput)
        assert len(output.messages) == 2
        assert output.total == 10
        chat_repo.get_history.assert_called_once_with(
            user_id=user_id,
            limit=5,
            offset=0,
            conversation_id=conv_id,
        )

    async def test_caps_page_size_at_100(
        self,
        get_history_uc: GetChatHistoryUseCase,
        chat_repo: AsyncMock,
    ) -> None:
        user_id = UserId("user1")
        chat_repo.count_by_user.return_value = Ok(200)
        chat_repo.get_history.return_value = Ok([])

        result = await get_history_uc(GetChatHistoryInput(user_id=user_id, page=1, page_size=500))

        assert result.is_ok()
        chat_repo.get_history.assert_called_once_with(
            user_id=user_id,
            limit=100,
            offset=0,
            conversation_id=None,
        )

    async def test_computes_offset_correctly(
        self,
        get_history_uc: GetChatHistoryUseCase,
        chat_repo: AsyncMock,
    ) -> None:
        user_id = UserId("user1")
        chat_repo.count_by_user.return_value = Ok(50)
        chat_repo.get_history.return_value = Ok([])

        result = await get_history_uc(GetChatHistoryInput(user_id=user_id, page=3, page_size=10))

        assert result.is_ok()
        chat_repo.get_history.assert_called_once_with(
            user_id=user_id,
            limit=10,
            offset=20,
            conversation_id=None,
        )

    async def test_repo_error_on_count(
        self,
        get_history_uc: GetChatHistoryUseCase,
        chat_repo: AsyncMock,
    ) -> None:
        chat_repo.count_by_user.return_value = Err(AppError.INTERNAL)

        result = await get_history_uc(GetChatHistoryInput(user_id=UserId("u1")))

        assert result.is_err()
        assert result.unwrap_err() is AppError.INTERNAL

    async def test_repo_error_on_get_history(
        self,
        get_history_uc: GetChatHistoryUseCase,
        chat_repo: AsyncMock,
    ) -> None:
        chat_repo.count_by_user.return_value = Ok(0)
        chat_repo.get_history.return_value = Err(AppError.UNAVAILABLE)

        result = await get_history_uc(GetChatHistoryInput(user_id=UserId("u1")))

        assert result.is_err()
        assert result.unwrap_err() is AppError.UNAVAILABLE


# ═══════════════════════════════════════════════════════════════════════
# ListConversationsUseCase
# ═══════════════════════════════════════════════════════════════════════


class TestListConversations:
    async def test_lists_conversations_for_user(
        self,
        list_uc: ListConversationsUseCase,
        conv_repo: AsyncMock,
    ) -> None:
        user_id = UserId("user1")
        convs = [_make_conv(user_id=user_id) for _ in range(3)]
        conv_repo.list_for_user.return_value = Ok(convs)

        result = await list_uc(ListConversationsInput(user_id=user_id))

        assert result.is_ok()
        output = result.unwrap()
        assert isinstance(output, ListConversationsOutput)
        assert len(output.conversations) == 3

    async def test_excludes_archived_by_default(
        self,
        list_uc: ListConversationsUseCase,
        conv_repo: AsyncMock,
    ) -> None:
        user_id = UserId("user1")
        conv_repo.list_for_user.return_value = Ok([])

        result = await list_uc(ListConversationsInput(user_id=user_id))

        assert result.is_ok()
        conv_repo.list_for_user.assert_called_once_with(user_id=user_id, include_archived=False)

    async def test_includes_archived_when_requested(
        self,
        list_uc: ListConversationsUseCase,
        conv_repo: AsyncMock,
    ) -> None:
        user_id = UserId("user1")
        conv_repo.list_for_user.return_value = Ok([])

        result = await list_uc(ListConversationsInput(user_id=user_id, include_archived=True))

        assert result.is_ok()
        conv_repo.list_for_user.assert_called_once_with(user_id=user_id, include_archived=True)

    async def test_repo_error(
        self,
        list_uc: ListConversationsUseCase,
        conv_repo: AsyncMock,
    ) -> None:
        conv_repo.list_for_user.return_value = Err(AppError.INTERNAL)

        result = await list_uc(ListConversationsInput(user_id=UserId("u1")))

        assert result.is_err()
        assert result.unwrap_err() is AppError.INTERNAL


# ═══════════════════════════════════════════════════════════════════════
# RenameConversationUseCase
# ═══════════════════════════════════════════════════════════════════════


class TestRenameConversation:
    async def test_renames_owned_conversation(
        self,
        rename_uc: RenameConversationUseCase,
        conv_repo: AsyncMock,
    ) -> None:
        user_id = UserId("user1")
        conv_id = mk_conversation_id()
        conv = _make_conv(user_id=user_id, conv_id=conv_id, title="Old title")
        renamed = _make_conv(user_id=user_id, conv_id=conv_id, title="New title")
        conv_repo.get_by_id.return_value = Ok(conv)
        conv_repo.update_title.return_value = Ok(renamed)

        result = await rename_uc(RenameConversationInput(user_id=user_id, conversation_id=conv_id, title="New title"))

        assert result.is_ok()
        output = result.unwrap()
        assert isinstance(output, RenameConversationOutput)
        assert output.conversation.title == "New title"

    async def test_not_found(
        self,
        rename_uc: RenameConversationUseCase,
        conv_repo: AsyncMock,
    ) -> None:
        conv_repo.get_by_id.return_value = Ok(None)

        result = await rename_uc(
            RenameConversationInput(
                user_id=UserId("u1"),
                conversation_id=mk_conversation_id(),
                title="New",
            )
        )

        assert result.is_err()
        assert result.unwrap_err() is AppError.NOT_FOUND

    async def test_forbidden(
        self,
        rename_uc: RenameConversationUseCase,
        conv_repo: AsyncMock,
    ) -> None:
        conv_id = mk_conversation_id()
        conv = _make_conv(user_id=UserId("owner"), conv_id=conv_id)
        conv_repo.get_by_id.return_value = Ok(conv)

        result = await rename_uc(
            RenameConversationInput(
                user_id=UserId("other"),
                conversation_id=conv_id,
                title="New",
            )
        )

        assert result.is_err()
        assert result.unwrap_err() is AppError.FORBIDDEN

    async def test_repo_error_on_get(
        self,
        rename_uc: RenameConversationUseCase,
        conv_repo: AsyncMock,
    ) -> None:
        conv_repo.get_by_id.return_value = Err(AppError.INTERNAL)

        result = await rename_uc(
            RenameConversationInput(
                user_id=UserId("u1"),
                conversation_id=mk_conversation_id(),
                title="New",
            )
        )

        assert result.is_err()

    async def test_repo_error_on_update(
        self,
        rename_uc: RenameConversationUseCase,
        conv_repo: AsyncMock,
    ) -> None:
        user_id = UserId("u1")
        conv_id = mk_conversation_id()
        conv = _make_conv(user_id=user_id, conv_id=conv_id)
        conv_repo.get_by_id.return_value = Ok(conv)
        conv_repo.update_title.return_value = Err(AppError.UNAVAILABLE)

        result = await rename_uc(
            RenameConversationInput(
                user_id=user_id,
                conversation_id=conv_id,
                title="New",
            )
        )

        assert result.is_err()
        assert result.unwrap_err() is AppError.UNAVAILABLE
