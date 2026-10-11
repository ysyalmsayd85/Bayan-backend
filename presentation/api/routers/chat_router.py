from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import StreamingResponse

from application.dto.chat_dto import (
    ArchiveConversationInput,
    BookContextDTO,
    CreateConversationInput,
    DeleteChatHistoryInput,
    DeleteChatMessageInput,
    DeleteConversationInput,
    EditChatMessageInput,
    GetChatHistoryInput,
    ListConversationsInput,
    ReactToMessageInput,
    RegenerateChatMessageInput,
    RemoveReactionInput,
    RenameConversationInput,
    SendChatMessageInput,
    TogglePinConversationInput,
    UploadChatImageInput,
)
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
from application.use_cases.chat.toggle_pin_conversation_uc import TogglePinConversationUseCase
from application.use_cases.chat.upload_chat_image_uc import UploadChatImageUseCase
from presentation.api.auth_deps import get_current_user
from presentation.api.dependencies import (
    get_archive_conversation_uc,
    get_chat_repo,
    get_create_conversation_uc,
    get_delete_chat_history_uc,
    get_delete_chat_message_uc,
    get_delete_conversation_uc,
    get_edit_chat_message_uc,
    get_get_chat_history_uc,
    get_list_conversations_uc,
    get_react_to_message_uc,
    get_regenerate_chat_message_uc,
    get_remove_reaction_uc,
    get_rename_conversation_uc,
    get_send_chat_message_stream_uc,
    get_toggle_pin_conversation_uc,
    get_upload_chat_image_uc,
    http_error,
)
from presentation.api.rate_limiter import per_user_request_limiter
from presentation.api.schemas.chat_schema import (
    ArchiveConversationOut,
    ChatDeleteOut,
    ChatHistoryOut,
    ChatImageOut,
    ChatMessageOut,
    ChatMessageReactionCount,
    ChatSendIn,
    ConversationOut,
    CreateConversationIn,
    CreateConversationOut,
    DeleteConversationOut,
    EditMessageIn,
    EditMessageOut,
    ListConversationsOut,
    MessageReactionIn,
    MessageReactionOut,
    RegenerateMessageIn,
    RenameConversationIn,
    RenameConversationOut,
    TogglePinOut,
)
from shared.errors import AppError
from shared.ids import ConversationId, UserId
from shared.pagination import clamp_limit

logger = logging.getLogger("bayan.api.chat")

router = APIRouter(prefix="/chat", tags=["chat"])

_MAX_CHAT_IMAGE_BYTES = 10 * 1024 * 1024  # 10MB


def _fmt_dt(dt) -> str | None:
    if dt is None:
        return None
    return dt.isoformat() if hasattr(dt, "isoformat") else str(dt)


async def _read_upload_bounded(file: UploadFile, max_bytes: int) -> bytes | None:
    """Read an UploadFile fully in chunks, returning None if it exceeds *max_bytes*."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(256 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


# ── Streaming send ───────────────────────────────────────────────────────────


@router.post("/send")
async def chat_send(
    body: ChatSendIn,
    current_user: UserId = Depends(get_current_user),
    _rate_limit: None = Depends(per_user_request_limiter),
    uc: SendChatMessageStreamUseCase = Depends(get_send_chat_message_stream_uc),
) -> StreamingResponse:
    conversation_id = ConversationId(body.conversation_id) if body.conversation_id else None

    book = (
        BookContextDTO(
            book_id=body.book.book_id,
            title=body.book.title,
            author=body.book.author,
            cover=body.book.cover,
            content_preview=body.book.content_preview,
        )
        if body.book
        else None
    )

    return StreamingResponse(
        uc.stream(
            SendChatMessageInput(
                user_id=current_user,
                conversation_id=conversation_id,
                message=body.message,
                history=body.history,
                book=book,
            )
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ── History (per-conversation or all) ────────────────────────────────────────


@router.post("/images/upload", response_model=ChatImageOut)
async def upload_chat_image(
    file: UploadFile = File(...),
    current_user: UserId = Depends(get_current_user),
    _rate_limit: None = Depends(per_user_request_limiter),
    uc: UploadChatImageUseCase = Depends(get_upload_chat_image_uc),
) -> ChatImageOut:
    data = await _read_upload_bounded(file, _MAX_CHAT_IMAGE_BYTES)
    if data is None:
        raise http_error(AppError.FILE_TOO_LARGE)
    result = await uc(
        UploadChatImageInput(
            user_id=current_user,
            file_data=data,
            filename=file.filename or "image",
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    out = result.unwrap()
    return ChatImageOut(
        id=out.id,
        url=out.url,
        mime_type=out.mime_type,
        width=out.width,
        height=out.height,
        alt=out.alt,
    )


@router.get("/history", response_model=ChatHistoryOut)
async def chat_history(
    conversation_id: str | None = None,
    page: int = 1,
    page_size: int = 50,
    current_user: UserId = Depends(get_current_user),
    uc: GetChatHistoryUseCase = Depends(get_get_chat_history_uc),
    chat_repo: ChatRepo = Depends(get_chat_repo),
) -> ChatHistoryOut:
    cid = ConversationId(conversation_id) if conversation_id else None
    result = await uc(
        GetChatHistoryInput(
            user_id=current_user,
            conversation_id=cid,
            page=max(1, page),
            page_size=clamp_limit(page_size),
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()

    reaction_result = await chat_repo.get_reactions_for_messages(
        user_id=current_user,
        message_ids=[m.id for m in output.messages],
    )
    reaction_map = reaction_result.unwrap() if reaction_result.is_ok() else {}

    return ChatHistoryOut(
        messages=[
            ChatMessageOut(
                id=m.id,
                role=m.role,
                content=m.content,
                created_at=_fmt_dt(m.created_at),
                reaction=reaction_map.get(m.id).reaction if reaction_map.get(m.id) else None,
                bookmarked=bool(reaction_map.get(m.id).bookmarked if reaction_map.get(m.id) else False),
                reactions=[
                    ChatMessageReactionCount(type=t, count=c)
                    for t, c in (reaction_map.get(m.id).counts if reaction_map.get(m.id) else {}).items()
                ],
            )
            for m in output.messages
        ],
        total=output.total,
    )


@router.delete("/history", response_model=ChatDeleteOut)
async def delete_chat_history(
    conversation_id: str | None = None,
    current_user: UserId = Depends(get_current_user),
    uc: DeleteChatHistoryUseCase = Depends(get_delete_chat_history_uc),
) -> ChatDeleteOut:
    cid = ConversationId(conversation_id) if conversation_id else None
    result = await uc(
        DeleteChatHistoryInput(
            user_id=current_user,
            conversation_id=cid,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    return ChatDeleteOut(deleted_count=result.unwrap().deleted_count)


# ── Conversation CRUD ────────────────────────────────────────────────────────


@router.get("/conversations", response_model=ListConversationsOut)
async def list_conversations(
    include_archived: bool = False,
    current_user: UserId = Depends(get_current_user),
    uc: ListConversationsUseCase = Depends(get_list_conversations_uc),
) -> ListConversationsOut:
    result = await uc(
        ListConversationsInput(
            user_id=current_user,
            include_archived=include_archived,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return ListConversationsOut(
        conversations=[
            ConversationOut(
                id=c.id,
                title=c.title,
                is_pinned=c.is_pinned,
                is_archived=c.is_archived,
                created_at=_fmt_dt(c.created_at),
                updated_at=_fmt_dt(c.updated_at),
            )
            for c in output.conversations
        ]
    )


@router.post("/conversations", response_model=CreateConversationOut, status_code=201)
async def create_conversation(
    body: CreateConversationIn = CreateConversationIn(),
    current_user: UserId = Depends(get_current_user),
    uc: CreateConversationUseCase = Depends(get_create_conversation_uc),
) -> CreateConversationOut:
    try:
        result = await uc(
            CreateConversationInput(
                user_id=current_user,
                title=body.title,
            )
        )
    except Exception as exc:
        logger.warning("create_conversation failed: %s", exc, exc_info=True)
        raise http_error(AppError.INTERNAL)
    if result.is_err():
        raise http_error(result.unwrap_err())
    conv = result.unwrap().conversation
    return CreateConversationOut(
        id=conv.id,
        title=conv.title,
        created_at=_fmt_dt(conv.created_at),
    )


@router.patch("/conversations/{conversation_id}/rename", response_model=RenameConversationOut)
async def rename_conversation(
    conversation_id: str,
    body: RenameConversationIn,
    current_user: UserId = Depends(get_current_user),
    uc: RenameConversationUseCase = Depends(get_rename_conversation_uc),
) -> RenameConversationOut:
    result = await uc(
        RenameConversationInput(
            user_id=current_user,
            conversation_id=ConversationId(conversation_id),
            title=body.title,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    conv = result.unwrap().conversation
    return RenameConversationOut(
        id=conv.id,
        title=conv.title,
        updated_at=_fmt_dt(conv.updated_at),
    )


@router.post("/conversations/{conversation_id}/pin", response_model=TogglePinOut)
async def toggle_pin_conversation(
    conversation_id: str,
    current_user: UserId = Depends(get_current_user),
    uc: TogglePinConversationUseCase = Depends(get_toggle_pin_conversation_uc),
) -> TogglePinOut:
    result = await uc(
        TogglePinConversationInput(
            user_id=current_user,
            conversation_id=ConversationId(conversation_id),
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    conv = result.unwrap().conversation
    return TogglePinOut(
        id=conv.id,
        is_pinned=conv.is_pinned,
        updated_at=_fmt_dt(conv.updated_at),
    )


@router.post("/conversations/{conversation_id}/archive", response_model=ArchiveConversationOut)
async def archive_conversation(
    conversation_id: str,
    current_user: UserId = Depends(get_current_user),
    uc: ArchiveConversationUseCase = Depends(get_archive_conversation_uc),
) -> ArchiveConversationOut:
    result = await uc(
        ArchiveConversationInput(
            user_id=current_user,
            conversation_id=ConversationId(conversation_id),
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    conv = result.unwrap().conversation
    return ArchiveConversationOut(
        id=conv.id,
        is_archived=conv.is_archived,
        updated_at=_fmt_dt(conv.updated_at),
    )


@router.delete("/conversations/{conversation_id}", response_model=DeleteConversationOut)
async def delete_conversation(
    conversation_id: str,
    current_user: UserId = Depends(get_current_user),
    uc: DeleteConversationUseCase = Depends(get_delete_conversation_uc),
) -> DeleteConversationOut:
    result = await uc(
        DeleteConversationInput(
            user_id=current_user,
            conversation_id=ConversationId(conversation_id),
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    return DeleteConversationOut(deleted_count=result.unwrap().deleted_count)


# ── Edit & Regenerate (F6.2 / F6.3) ──────────────────────────────────────────


@router.post("/messages/{message_id}/react", response_model=MessageReactionOut)
async def react_to_message(
    message_id: str,
    body: MessageReactionIn,
    current_user: UserId = Depends(get_current_user),
    _rate_limit: None = Depends(per_user_request_limiter),
    uc: ReactToMessageUseCase = Depends(get_react_to_message_uc),
) -> MessageReactionOut:
    result = await uc(
        ReactToMessageInput(
            message_id=message_id,
            user_id=current_user,
            reaction_type=body.type,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    state = result.unwrap()
    return MessageReactionOut(
        message_id=state.message_id,
        reaction=state.reaction,
        bookmarked=state.bookmarked,
    )


@router.delete("/messages/{message_id}/react", response_model=MessageReactionOut)
async def remove_message_reaction(
    message_id: str,
    type: str,
    current_user: UserId = Depends(get_current_user),
    _rate_limit: None = Depends(per_user_request_limiter),
    uc: RemoveReactionUseCase = Depends(get_remove_reaction_uc),
) -> MessageReactionOut:
    result = await uc(
        RemoveReactionInput(
            message_id=message_id,
            user_id=current_user,
            reaction_type=type,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    state = result.unwrap()
    return MessageReactionOut(
        message_id=state.message_id,
        reaction=state.reaction,
        bookmarked=state.bookmarked,
    )


@router.delete("/messages/{message_id}", response_model=ChatDeleteOut)
async def delete_message(
    message_id: str,
    current_user: UserId = Depends(get_current_user),
    _rate_limit: None = Depends(per_user_request_limiter),
    uc: DeleteChatMessageUseCase = Depends(get_delete_chat_message_uc),
) -> ChatDeleteOut:
    result = await uc(
        DeleteChatMessageInput(
            user_id=current_user,
            message_id=message_id,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    return ChatDeleteOut(deleted_count=result.unwrap().deleted_count)


@router.patch("/messages/{message_id}", response_model=EditMessageOut)
async def edit_message(
    message_id: str,
    body: EditMessageIn,
    current_user: UserId = Depends(get_current_user),
    _rate_limit: None = Depends(per_user_request_limiter),
    uc: EditChatMessageUseCase = Depends(get_edit_chat_message_uc),
) -> EditMessageOut:
    result = await uc(
        EditChatMessageInput(
            user_id=current_user,
            message_id=message_id,
            content=body.content,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    msg = result.unwrap().message
    return EditMessageOut(
        message_id=msg.id,
        role=msg.role,
        content=msg.content,
        conversation_id=str(msg.conversation_id) if msg.conversation_id else None,
        updated_at=_fmt_dt(msg.created_at),
    )


@router.post("/regenerate")
async def regenerate_message(
    body: RegenerateMessageIn,
    current_user: UserId = Depends(get_current_user),
    _rate_limit: None = Depends(per_user_request_limiter),
    uc: RegenerateChatMessageUseCase = Depends(get_regenerate_chat_message_uc),
) -> StreamingResponse:
    return StreamingResponse(
        uc.stream(
            RegenerateChatMessageInput(
                user_id=current_user,
                message_id=body.message_id,
            )
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
