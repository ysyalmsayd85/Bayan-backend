from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from shared.ids import ConversationId, UserId


@dataclass(frozen=True, slots=True, kw_only=True)
class ConversationDTO:
    id: ConversationId
    user_id: UserId
    title: str
    is_pinned: bool = False
    is_archived: bool = False
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class ChatMessageDTO:
    id: str
    user_id: UserId
    conversation_id: ConversationId | None = None
    role: str
    content: str
    created_at: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class UploadChatImageInput:
    user_id: UserId
    file_data: bytes
    filename: str


@dataclass(frozen=True, slots=True, kw_only=True)
class UploadChatImageOutput:
    id: str
    url: str
    width: int | None = None
    height: int | None = None
    alt: str = ""
    mime_type: str = ""


@dataclass(frozen=True, slots=True, kw_only=True)
class MessageReactionState:
    message_id: str
    reaction: str | None = None
    bookmarked: bool = False
    counts: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True, slots=True, kw_only=True)
class ReactToMessageInput:
    message_id: str
    user_id: UserId
    reaction_type: str


@dataclass(frozen=True, slots=True, kw_only=True)
class RemoveReactionInput:
    message_id: str
    user_id: UserId
    reaction_type: str


@dataclass(frozen=True, slots=True, kw_only=True)
class BookContextDTO:
    book_id: str
    title: str | None = None
    author: str | None = None
    cover: str | None = None
    content_preview: str | None = None

    def details(self) -> str:
        parts = [p for p in (self.title, self.author) if p]
        return " — ".join(parts) if parts else ""


@dataclass(frozen=True, slots=True, kw_only=True)
class SendChatMessageInput:
    user_id: UserId
    conversation_id: ConversationId | None = None
    message: str
    history: list[dict] = field(default_factory=list)
    book: BookContextDTO | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SendChatMessageOutput:
    reply: str
    route: str
    conversation_id: ConversationId | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class GetChatHistoryInput:
    user_id: UserId
    conversation_id: ConversationId | None = None
    page: int = 1
    page_size: int = 50


@dataclass(frozen=True, slots=True, kw_only=True)
class GetChatHistoryOutput:
    messages: list[ChatMessageDTO]
    total: int


@dataclass(frozen=True, slots=True, kw_only=True)
class DeleteChatHistoryInput:
    user_id: UserId
    conversation_id: ConversationId | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class DeleteChatHistoryOutput:
    deleted_count: int


@dataclass(frozen=True, slots=True, kw_only=True)
class DeleteChatMessageInput:
    user_id: UserId
    message_id: str


@dataclass(frozen=True, slots=True, kw_only=True)
class DeleteChatMessageOutput:
    deleted_count: int


@dataclass(frozen=True, slots=True, kw_only=True)
class CreateConversationInput:
    user_id: UserId
    title: str = "New conversation"


@dataclass(frozen=True, slots=True, kw_only=True)
class CreateConversationOutput:
    conversation: ConversationDTO


@dataclass(frozen=True, slots=True, kw_only=True)
class ListConversationsInput:
    user_id: UserId
    include_archived: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class ListConversationsOutput:
    conversations: list[ConversationDTO]


@dataclass(frozen=True, slots=True, kw_only=True)
class RenameConversationInput:
    user_id: UserId
    conversation_id: ConversationId
    title: str


@dataclass(frozen=True, slots=True, kw_only=True)
class RenameConversationOutput:
    conversation: ConversationDTO


@dataclass(frozen=True, slots=True, kw_only=True)
class TogglePinConversationInput:
    user_id: UserId
    conversation_id: ConversationId


@dataclass(frozen=True, slots=True, kw_only=True)
class TogglePinConversationOutput:
    conversation: ConversationDTO


@dataclass(frozen=True, slots=True, kw_only=True)
class ArchiveConversationInput:
    user_id: UserId
    conversation_id: ConversationId


@dataclass(frozen=True, slots=True, kw_only=True)
class ArchiveConversationOutput:
    conversation: ConversationDTO


@dataclass(frozen=True, slots=True, kw_only=True)
class DeleteConversationInput:
    user_id: UserId
    conversation_id: ConversationId


@dataclass(frozen=True, slots=True, kw_only=True)
class DeleteConversationOutput:
    deleted_count: int


@dataclass(frozen=True, slots=True, kw_only=True)
class EditChatMessageInput:
    user_id: UserId
    message_id: str
    content: str


@dataclass(frozen=True, slots=True, kw_only=True)
class EditChatMessageOutput:
    message: ChatMessageDTO


@dataclass(frozen=True, slots=True, kw_only=True)
class RegenerateChatMessageInput:
    user_id: UserId
    message_id: str


@dataclass(frozen=True, slots=True, kw_only=True)
class RegenerateChatMessageOutput:
    conversation_id: ConversationId | None = None
    route: str = ""
