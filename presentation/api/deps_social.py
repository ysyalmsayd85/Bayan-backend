"""presentation/api/deps_social.py.

Notifications, chat, and gamification use case providers.
Extracted from deps_features.py in Stage 2.3.
"""

from __future__ import annotations

from fastapi import Depends

from application.ports.repositories.chat_repo import ChatRepo
from application.use_cases.chat.archive_conversation_uc import ArchiveConversationUseCase
from application.use_cases.chat.create_conversation_uc import CreateConversationUseCase
from application.use_cases.chat.delete_chat_history_uc import DeleteChatHistoryUseCase
from application.use_cases.chat.delete_chat_message_uc import DeleteChatMessageUseCase
from application.use_cases.chat.delete_conversation_uc import DeleteConversationUseCase
from application.use_cases.chat.edit_chat_message_uc import EditChatMessageUseCase
from application.use_cases.chat.get_chat_history_uc import GetChatHistoryUseCase
from application.use_cases.chat.list_conversations_uc import ListConversationsUseCase
from application.use_cases.chat.react_to_message_uc import ReactToMessageUseCase
from application.use_cases.chat.regenerate_chat_message_uc import RegenerateChatMessageUseCase
from application.use_cases.chat.remove_reaction_uc import RemoveReactionUseCase
from application.use_cases.chat.rename_conversation_uc import RenameConversationUseCase
from application.use_cases.chat.send_chat_message_stream_uc import SendChatMessageStreamUseCase
from application.use_cases.chat.send_chat_message_uc import SendChatMessageUseCase
from application.use_cases.chat.toggle_pin_conversation_uc import TogglePinConversationUseCase
from application.use_cases.chat.upload_chat_image_uc import UploadChatImageUseCase
from application.use_cases.gamification.daily_checkin_uc import DailyCheckinUseCase
from application.use_cases.gamification.get_gamification_state_uc import GetGamificationStateUseCase
from application.use_cases.gamification.list_checkins_uc import ListCheckinsUseCase
from application.use_cases.notifications.delete_notification_uc import DeleteNotificationUseCase
from application.use_cases.notifications.get_preferences_uc import GetNotificationPreferencesUseCase
from application.use_cases.notifications.list_notifications_uc import ListNotificationsUseCase
from application.use_cases.notifications.mark_all_notifications_read_uc import MarkAllNotificationsReadUseCase
from application.use_cases.notifications.mark_notification_read_uc import MarkNotificationReadUseCase
from application.use_cases.notifications.update_preferences_uc import UpdateNotificationPreferenceUseCase
from presentation.api.deps_core import get_container, resolve_dep

# ── Notifications ─────────────────────────────────────────────────────────


def get_list_notifications_uc(container: object = Depends(get_container)) -> ListNotificationsUseCase:
    return resolve_dep(container, ListNotificationsUseCase, "ListNotificationsUseCase")


def get_mark_notification_read_uc(container: object = Depends(get_container)) -> MarkNotificationReadUseCase:
    return resolve_dep(container, MarkNotificationReadUseCase, "MarkNotificationReadUseCase")


def get_mark_all_notifications_read_uc(container: object = Depends(get_container)) -> MarkAllNotificationsReadUseCase:
    return resolve_dep(container, MarkAllNotificationsReadUseCase, "MarkAllNotificationsReadUseCase")


def get_delete_notification_uc(container: object = Depends(get_container)) -> DeleteNotificationUseCase:
    return resolve_dep(container, DeleteNotificationUseCase, "DeleteNotificationUseCase")


def get_notification_prefs_uc(container: object = Depends(get_container)) -> GetNotificationPreferencesUseCase:
    return resolve_dep(container, GetNotificationPreferencesUseCase, "GetNotificationPreferencesUseCase")


def get_update_notification_prefs_uc(container: object = Depends(get_container)) -> UpdateNotificationPreferenceUseCase:
    return resolve_dep(container, UpdateNotificationPreferenceUseCase, "UpdateNotificationPreferenceUseCase")


# ── Chat ──────────────────────────────────────────────────────────────────


def get_send_chat_message_uc(container: object = Depends(get_container)) -> SendChatMessageUseCase:
    return resolve_dep(container, SendChatMessageUseCase, "SendChatMessageUseCase")


def get_get_chat_history_uc(container: object = Depends(get_container)) -> GetChatHistoryUseCase:
    return resolve_dep(container, GetChatHistoryUseCase, "GetChatHistoryUseCase")


def get_delete_chat_history_uc(container: object = Depends(get_container)) -> DeleteChatHistoryUseCase:
    return resolve_dep(container, DeleteChatHistoryUseCase, "DeleteChatHistoryUseCase")


def get_delete_chat_message_uc(container: object = Depends(get_container)) -> DeleteChatMessageUseCase:
    return resolve_dep(container, DeleteChatMessageUseCase, "DeleteChatMessageUseCase")


def get_chat_repo(container: object = Depends(get_container)) -> ChatRepo:
    return resolve_dep(container, ChatRepo, "ChatRepo")  # type: ignore[type-abstract]


def get_send_chat_message_stream_uc(container: object = Depends(get_container)) -> SendChatMessageStreamUseCase:
    return resolve_dep(container, SendChatMessageStreamUseCase, "SendChatMessageStreamUseCase")


def get_create_conversation_uc(container: object = Depends(get_container)) -> CreateConversationUseCase:
    return resolve_dep(container, CreateConversationUseCase, "CreateConversationUseCase")


def get_list_conversations_uc(container: object = Depends(get_container)) -> ListConversationsUseCase:
    return resolve_dep(container, ListConversationsUseCase, "ListConversationsUseCase")


def get_rename_conversation_uc(container: object = Depends(get_container)) -> RenameConversationUseCase:
    return resolve_dep(container, RenameConversationUseCase, "RenameConversationUseCase")


def get_toggle_pin_conversation_uc(container: object = Depends(get_container)) -> TogglePinConversationUseCase:
    return resolve_dep(container, TogglePinConversationUseCase, "TogglePinConversationUseCase")


def get_archive_conversation_uc(container: object = Depends(get_container)) -> ArchiveConversationUseCase:
    return resolve_dep(container, ArchiveConversationUseCase, "ArchiveConversationUseCase")


def get_delete_conversation_uc(container: object = Depends(get_container)) -> DeleteConversationUseCase:
    return resolve_dep(container, DeleteConversationUseCase, "DeleteConversationUseCase")


def get_edit_chat_message_uc(container: object = Depends(get_container)) -> EditChatMessageUseCase:
    return resolve_dep(container, EditChatMessageUseCase, "EditChatMessageUseCase")


def get_regenerate_chat_message_uc(container: object = Depends(get_container)) -> RegenerateChatMessageUseCase:
    return resolve_dep(container, RegenerateChatMessageUseCase, "RegenerateChatMessageUseCase")


def get_upload_chat_image_uc(container: object = Depends(get_container)) -> UploadChatImageUseCase:
    return resolve_dep(container, UploadChatImageUseCase, "UploadChatImageUseCase")


def get_react_to_message_uc(container: object = Depends(get_container)) -> ReactToMessageUseCase:
    return resolve_dep(container, ReactToMessageUseCase, "ReactToMessageUseCase")


def get_remove_reaction_uc(container: object = Depends(get_container)) -> RemoveReactionUseCase:
    return resolve_dep(container, RemoveReactionUseCase, "RemoveReactionUseCase")


# ── Gamification ──────────────────────────────────────────────────────────


def get_gamification_state_uc(container: object = Depends(get_container)) -> GetGamificationStateUseCase:
    return resolve_dep(container, GetGamificationStateUseCase, "GetGamificationStateUseCase")


def get_daily_checkin_uc(container: object = Depends(get_container)) -> DailyCheckinUseCase:
    return resolve_dep(container, DailyCheckinUseCase, "DailyCheckinUseCase")


def get_list_checkins_uc(container: object = Depends(get_container)) -> ListCheckinsUseCase:
    return resolve_dep(container, ListCheckinsUseCase, "ListCheckinsUseCase")
