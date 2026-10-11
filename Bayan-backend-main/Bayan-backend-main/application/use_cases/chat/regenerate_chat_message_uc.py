"""Use Case: Regenerate the assistant reply to a user message (F6.2).

Gives users a "regenerate" action for an AI response: the previous
assistant reply after the target user message is deleted, then a fresh
LLM reply is generated (streamed) and persisted.

This is an async streaming use case — clients consume
`async stream(input_dto)` for SSE tokens, or call `__call__`
for a one-shot (non-streaming) reply.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncGenerator

from application.dto.chat_dto import (
    RegenerateChatMessageInput,
    RegenerateChatMessageOutput,
)
from application.ports.external.llm_port import LLMPort
from application.ports.repositories.chat_repo import ChatRepo
from application.use_cases.chat_use_case import ChatInput, ChatUseCase, _clean_reply
from shared.errors import AppError
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


def _sse_event(payload: dict) -> str:
    import json

    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


class RegenerateChatMessageUseCase:
    def __init__(
        self,
        chat_use_case: ChatUseCase,
        chat_repo: ChatRepo,
        llm: LLMPort,
    ) -> None:
        self._chat_use_case = chat_use_case
        self._chat_repo = chat_repo
        self._llm = llm

    async def __call__(
        self,
        input_dto: RegenerateChatMessageInput,
    ) -> Result[RegenerateChatMessageOutput, AppError]:
        """One-shot (non-streaming) regeneration path."""
        msg_result = await self._chat_repo.get_by_id(
            input_dto.message_id,
            input_dto.user_id,
        )
        if msg_result.is_err():
            return Err(msg_result.unwrap_err())
        msg = msg_result.unwrap()
        if msg is None:
            return Err(AppError.NOT_FOUND)
        if msg.role != "user":
            return Err(AppError.INVALID_INPUT)

        # Delete the assistant reply following this user message.
        history_result = await self._chat_repo.get_history(
            user_id=input_dto.user_id,
            limit=100,
            conversation_id=msg.conversation_id,
        )
        if history_result.is_err():
            return Err(history_result.unwrap_err())
        history = history_result.unwrap()

        idx = next((i for i, m in enumerate(history) if m.id == msg.id), None)
        if idx is not None and idx + 1 < len(history):
            nxt = history[idx + 1]
            if nxt.role == "assistant":
                await self._chat_repo.delete_message(nxt.id, input_dto.user_id)

        # Generate the fresh reply.
        system_prompt, user_prompt, route = await self._chat_use_case.build_prompts(
            ChatInput(
                user_id=input_dto.user_id,
                message=msg.content,
                history=None,
            )
        )
        reply_result = await self._llm.generate_chat_reply(
            system_prompt=system_prompt,
            chat_history=[],
            user_message=user_prompt,
        )
        if reply_result.is_err():
            return Err(reply_result.unwrap_err())
        reply = _clean_reply(reply_result.unwrap())

        persist_result = await self._chat_repo.add_message(
            user_id=input_dto.user_id,
            role="assistant",
            content=reply,
            conversation_id=msg.conversation_id,
        )
        if persist_result.is_err():
            logger.warning(
                "[RegenerateChatMessageUseCase] failed to persist reply: %s",
                persist_result.unwrap_err(),
            )

        await self._chat_repo.enforce_retention(
            user_id=input_dto.user_id,
            max_messages=100,
            conversation_id=msg.conversation_id,
        )

        return Ok(
            RegenerateChatMessageOutput(
                conversation_id=msg.conversation_id,
                route=route,
            )
        )

    async def stream(
        self,
        input_dto: RegenerateChatMessageInput,
    ) -> AsyncGenerator[str, None]:
        """Streaming regeneration — yields SSE token events."""
        msg_result = await self._chat_repo.get_by_id(
            input_dto.message_id,
            input_dto.user_id,
        )
        if msg_result.is_err():
            yield _sse_event({"type": "error", "code": "INTERNAL"})
            yield _sse_event({"type": "done", "content": ""})
            return
        msg = msg_result.unwrap()
        if msg is None:
            yield _sse_event({"type": "error", "code": "NOT_FOUND"})
            yield _sse_event({"type": "done", "content": ""})
            return
        if msg.role != "user":
            yield _sse_event({"type": "error", "code": "INVALID_INPUT"})
            yield _sse_event({"type": "done", "content": ""})
            return

        # Delete the stale assistant reply after this user message.
        history_result = await self._chat_repo.get_history(
            user_id=input_dto.user_id,
            limit=100,
            conversation_id=msg.conversation_id,
        )
        if history_result.is_err():
            yield _sse_event({"type": "error", "code": "INTERNAL"})
            yield _sse_event({"type": "done", "content": ""})
            return
        history = history_result.unwrap()
        idx = next((i for i, m in enumerate(history) if m.id == msg.id), None)
        if idx is not None and idx + 1 < len(history):
            nxt = history[idx + 1]
            if nxt.role == "assistant":
                await self._chat_repo.delete_message(nxt.id, input_dto.user_id)

        # Stream a fresh reply.
        system_prompt, user_prompt, route = await self._chat_use_case.build_prompts(
            ChatInput(
                user_id=input_dto.user_id,
                message=msg.content,
                history=None,
            )
        )
        full_reply_parts: list[str] = []
        try:
            async for token in self._llm.generate_chat_reply_stream(
                system_prompt=system_prompt,
                chat_history=[],
                user_message=user_prompt,
            ):
                full_reply_parts.append(token)
                yield _sse_event({"type": "token", "content": token})
        except Exception as exc:
            logger.error("[RegenerateChatMessageUseCase] stream error: %s", exc)
            yield _sse_event({"type": "error", "code": "INTERNAL"})
            yield _sse_event({"type": "done", "content": ""})
            return

        full_reply = _clean_reply("".join(full_reply_parts))
        persist_result = await self._chat_repo.add_message(
            user_id=input_dto.user_id,
            role="assistant",
            content=full_reply,
            conversation_id=msg.conversation_id,
        )
        if persist_result.is_err():
            logger.warning(
                "[RegenerateChatMessageUseCase] failed to persist reply: %s",
                persist_result.unwrap_err(),
            )
        await self._chat_repo.enforce_retention(
            user_id=input_dto.user_id,
            max_messages=100,
            conversation_id=msg.conversation_id,
        )

        yield _sse_event(
            {
                "type": "done",
                "content": "",
                "route": route,
                "conversation_id": str(msg.conversation_id) if msg.conversation_id else "",
            }
        )
