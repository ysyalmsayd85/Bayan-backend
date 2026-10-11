"""Use Case: Send Chat Message with TRUE streaming.

application/use_cases/chat/send_chat_message_stream_uc.py
──────────────────────────────────────────────────────────────────────────────
Streams tokens from the LLM as they arrive, persisting the assistant reply
incrementally so a dropped connection does not lose the whole turn.

R24 (SSE correctness):
- A quiet model is kept alive with an SSE comment heartbeat and a turn that
  produces no token within a hard read timeout is aborted with an error event.
- The assistant message is flushed to the repository while streaming (and
  again in a ``finally`` block) so even an aborted stream leaves the partial
  reply persisted.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncGenerator, Sequence
from contextlib import suppress

from application.dto.chat_dto import SendChatMessageInput
from application.ports.external.llm_port import LLMPort
from application.ports.repositories.chat_repo import ChatRepo
from application.ports.repositories.conversation_repo import ConversationRepo
from application.use_cases.chat_use_case import ChatInput, ChatUseCase, _clean_reply
from shared.ids import ConversationId, UserId

logger = logging.getLogger(__name__)

# Send an SSE comment at least this often while the model is quiet.
HEARTBEAT_INTERVAL_SECONDS = 15.0
# Abort the turn when no token has arrived for this long.
STREAM_READ_TIMEOUT_SECONDS = 60.0
# Persist the partial assistant reply at most once per this interval.
FLUSH_INTERVAL_SECONDS = 1.0


class SendChatMessageStreamUseCase:
    def __init__(
        self,
        chat_use_case: ChatUseCase,
        chat_repo: ChatRepo,
        conversation_repo: ConversationRepo,
        llm: LLMPort,
        *,
        heartbeat_interval: float = HEARTBEAT_INTERVAL_SECONDS,
        read_timeout: float = STREAM_READ_TIMEOUT_SECONDS,
        flush_interval: float = FLUSH_INTERVAL_SECONDS,
    ) -> None:
        self._chat_use_case = chat_use_case
        self._chat_repo = chat_repo
        self._conversation_repo = conversation_repo
        self._llm = llm
        self._heartbeat_interval = heartbeat_interval
        self._read_timeout = read_timeout
        self._flush_interval = flush_interval

    async def _flush_assistant(
        self,
        user_id: UserId,
        conversation_id: ConversationId,
        parts: Sequence[str],
        message_id: str | None,
    ) -> str | None:
        """Insert/update the streamed assistant message with the content so far.

        Returns the persisted message id (or the previous one on failure).
        """
        content = _clean_reply("".join(parts))
        if not content:
            return message_id

        if message_id is None:
            result = await self._chat_repo.add_message(
                user_id=user_id,
                role="assistant",
                content=content,
                conversation_id=conversation_id,
            )
            if result.is_err():
                logger.warning(
                    "[SendChatMessageStreamUseCase] failed to persist assistant message: %s",
                    result.unwrap_err(),
                )
                return None
            return result.unwrap().id

        update_result = await self._chat_repo.update_assistant_message(message_id, user_id, content)
        if update_result.is_err():
            logger.warning(
                "[SendChatMessageStreamUseCase] failed to flush assistant message: %s",
                update_result.unwrap_err(),
            )
        return message_id

    async def stream(
        self,
        input_dto: SendChatMessageInput,
    ) -> AsyncGenerator[str, None]:
        """Stream tokens from the LLM. Yields SSE-formatted data lines.

        Flow:
        1. Ensure conversation exists (create if needed)
        2. Persist user message
        3. Build prompts via ChatUseCase
        4. Stream from LLM with heartbeat + hard read timeout, flushing the
           assistant reply incrementally
        5. Persist the final assistant message + enforce retention
        """
        message = (input_dto.message or "").strip()
        if not message:
            yield _sse_event({"type": "error", "code": "INVALID_INPUT"})
            yield _sse_event({"type": "done", "content": ""})
            return

        # ── 1. Ensure conversation ──────────────────────────────────────────
        conversation_id = input_dto.conversation_id
        if not conversation_id:
            conv_result = await self._conversation_repo.create(
                user_id=input_dto.user_id,
                title=message[:80],
            )
            if conv_result.is_err():
                yield _sse_event({"type": "error", "code": "INTERNAL"})
                yield _sse_event({"type": "done", "content": ""})
                return
            conversation_id = conv_result.unwrap().id

        # ── 2. Persist user message ─────────────────────────────────────────
        user_msg_result = await self._chat_repo.add_message(
            user_id=input_dto.user_id,
            role="user",
            content=message,
            conversation_id=conversation_id,
        )
        if user_msg_result.is_err():
            yield _sse_event({"type": "error", "code": "INTERNAL"})
            yield _sse_event({"type": "done", "content": ""})
            return

        # ── 3. Build prompts ────────────────────────────────────────────────
        system_prompt, user_prompt, route = await self._chat_use_case.build_prompts(
            ChatInput(
                user_id=input_dto.user_id,
                message=message,
                history=input_dto.history or None,
            )
        )

        book = input_dto.book
        if book is not None:
            system_prompt += (
                f"\n\n📖 السياق: المستخدم يقرأ حالياً كتاب '{book.title or book.details()}' "
                f"(ID: {book.book_id}). ركّزي النقاش على هذا الكتاب عند السؤال عنه."
            )
            if book.content_preview:
                system_prompt += f"\nمقتطف من الكتاب:\n{book.content_preview[:2000]}"

        # ── 4. Stream from LLM (heartbeat + hard read timeout) ──────────────
        full_reply_parts: list[str] = []
        assistant_message_id: str | None = None
        flushed = False
        stream_failed = False

        token_queue: asyncio.Queue[tuple[str, object]] = asyncio.Queue()

        async def _produce() -> None:
            try:
                async for token in self._llm.generate_chat_reply_stream(
                    system_prompt=system_prompt,
                    chat_history=[],
                    user_message=user_prompt,
                ):
                    await token_queue.put(("token", token))
            except Exception as exc:  # surface any adapter failure
                logger.error("[SendChatMessageStreamUseCase] streaming error: %s", exc)
                await token_queue.put(("error", exc))
            finally:
                await token_queue.put(("end", None))

        producer = asyncio.create_task(_produce())
        now = time.monotonic()
        last_token_at = now
        last_flush_at = now
        try:
            while True:
                try:
                    kind, value = await asyncio.wait_for(
                        token_queue.get(),
                        timeout=self._heartbeat_interval,
                    )
                except TimeoutError:
                    if time.monotonic() - last_token_at >= self._read_timeout:
                        logger.error(
                            "[SendChatMessageStreamUseCase] no token for %.1fs — aborting stream",
                            self._read_timeout,
                        )
                        stream_failed = True
                        break
                    # SSE comment keepalive (the FE parser ignores non-`data:` lines).
                    yield ": ping\n\n"
                    continue

                if kind == "end":
                    break
                if kind == "error":
                    stream_failed = True
                    break

                last_token_at = time.monotonic()
                full_reply_parts.append(str(value))
                yield _sse_event({"type": "token", "content": value})

                if time.monotonic() - last_flush_at >= self._flush_interval:
                    assistant_message_id = await self._flush_assistant(
                        input_dto.user_id,
                        conversation_id,
                        full_reply_parts,
                        assistant_message_id,
                    )
                    flushed = True
                    last_flush_at = time.monotonic()

            # Final flush for the normal / error / timeout paths. The
            # client-drop path is covered by the ``finally`` block below.
            assistant_message_id = await self._flush_assistant(
                input_dto.user_id,
                conversation_id,
                full_reply_parts,
                assistant_message_id,
            )
            flushed = True

            # ── 5. Enforce retention ────────────────────────────────────────
            retention_result = await self._chat_repo.enforce_retention(
                user_id=input_dto.user_id,
                max_messages=100,
                conversation_id=conversation_id,
            )
            if retention_result.is_err():
                logger.warning(
                    "[SendChatMessageStreamUseCase] retention enforcement failed: %s",
                    retention_result.unwrap_err(),
                )

            # ── 6. Done ─────────────────────────────────────────────────────
            if stream_failed:
                yield _sse_event({"type": "error", "code": "INTERNAL"})
                yield _sse_event({"type": "done", "content": ""})
                return

            yield _sse_event(
                {
                    "type": "done",
                    "content": "",
                    "route": route,
                    "conversation_id": str(conversation_id),
                }
            )
        finally:
            producer.cancel()
            with suppress(asyncio.CancelledError):
                await producer
            # Client disconnected mid-stream: persist the partial reply so the
            # turn is not lost. Best-effort — never raise from cleanup.
            if not flushed and full_reply_parts:
                with suppress(Exception):
                    await self._flush_assistant(
                        input_dto.user_id,
                        conversation_id,
                        full_reply_parts,
                        assistant_message_id,
                    )


def _sse_event(payload: dict) -> str:
    """Format a dict as an SSE data line."""
    import json

    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
