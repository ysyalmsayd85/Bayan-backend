from __future__ import annotations

from datetime import datetime

from pydantic import AliasChoices, BaseModel, Field


class ChatBookContext(BaseModel):
    # [id maps to book_id] Frontend sends { id, title, author, cover? } — validate id into book_id.
    book_id: str = Field(..., validation_alias=AliasChoices("id", "book_id"))
    title: str | None = None
    author: str | None = None
    cover: str | None = None
    content_preview: str | None = None


class ChatSendIn(BaseModel):
    message: str
    conversation_id: str | None = None
    history: list[dict] = []
    images: list[dict] = []
    system_prompt: str | None = None
    book: ChatBookContext | None = None
    context: dict | None = None


class ChatSendOut(BaseModel):
    reply: str
    route: str
    conversation_id: str | None = None


class ChatImageOut(BaseModel):
    id: str = ""
    url: str
    mime_type: str = ""
    width: int | None = None
    height: int | None = None
    alt: str = ""


class ChatMessageReactionCount(BaseModel):
    type: str
    count: int = 0


class ChatMessageOut(BaseModel):
    id: str = ""
    role: str
    content: str
    created_at: datetime | str | None = None
    reaction: str | None = None
    bookmarked: bool = False
    reactions: list[ChatMessageReactionCount] = []


class MessageReactionIn(BaseModel):
    type: str


class MessageReactionOut(BaseModel):
    message_id: str
    reaction: str | None = None
    bookmarked: bool = False


class ChatHistoryOut(BaseModel):
    messages: list[ChatMessageOut] = []
    total: int = 0


class ChatDeleteOut(BaseModel):
    deleted_count: int = 0


# ── Conversation schemas ──────────────────────────────────────────────────────


class ConversationOut(BaseModel):
    id: str
    title: str
    is_pinned: bool = False
    is_archived: bool = False
    message_count: int = 0
    created_at: datetime | str | None = None
    updated_at: datetime | str | None = None


class CreateConversationIn(BaseModel):
    title: str = "New conversation"


class CreateConversationOut(BaseModel):
    id: str
    title: str
    created_at: datetime | str | None = None


class ListConversationsOut(BaseModel):
    conversations: list[ConversationOut] = []


class RenameConversationIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)


class RenameConversationOut(BaseModel):
    id: str
    title: str
    updated_at: datetime | str | None = None


class TogglePinOut(BaseModel):
    id: str
    is_pinned: bool
    updated_at: datetime | str | None = None


class ArchiveConversationOut(BaseModel):
    id: str
    is_archived: bool
    updated_at: datetime | str | None = None


class DeleteConversationOut(BaseModel):
    deleted_count: int = 0


# ── Edit & Regenerate (F6.2 / F6.3) ──────────────────────────────────────────


class EditMessageIn(BaseModel):
    message_id: str | None = None
    content: str


class EditMessageOut(BaseModel):
    message_id: str
    role: str
    content: str
    conversation_id: str | None = None
    updated_at: datetime | str | None = None


class RegenerateMessageIn(BaseModel):
    message_id: str
