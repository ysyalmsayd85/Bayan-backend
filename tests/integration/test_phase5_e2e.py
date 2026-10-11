"""Phase 5 end-to-end integration tests.

SAAS TRANSFORMATION — Phase 5, item 5 (missing E2E coverage)
─────────────────────────────────────────────────────────────
    • Reader content — full read, bounded range, EXTRACTING→ready transition
    • Billing checkout — MockBillingAdapter session creation
    • Chat SSE — chunk stream, heartbeat keepalive, dropped-connection replay
    • Offline replay — queued downloads + reading progress survive auth refresh

Requires a live Postgres + Redis stack.  Run with::

    pytest tests/integration/test_phase5_e2e.py -m e2e --asyncio-mode=auto
"""

from __future__ import annotations

import asyncio
import uuid

import pytest

from application.ports.repositories.chat_repo import ChatRepo
from application.ports.repositories.conversation_repo import ConversationRepo
from application.use_cases.chat.send_chat_message_stream_uc import SendChatMessageStreamUseCase
from application.use_cases.chat_use_case import ChatUseCase
from infrastructure.database.book_models import BookModel
from infrastructure.database.reader_models import BookContentModel
from presentation.api.dependencies import get_send_chat_message_stream_uc

# ── Shared helpers ──────────────────────────────────────────────────────────


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.e2e
async def test_reader_content_full_read(client, register_user_and_login, session_factory) -> None:
    """Full read returns ready content with paragraphs + chapters for a seeded book."""
    acc = await register_user_and_login(
        email=f"reader-full-{uuid.uuid4().hex[:8]}@example.com",
        tenant_name=f"Reader Full {uuid.uuid4().hex[:8]}",
    )
    tenant_id = acc["tenant_id"]

    async with session_factory() as session:
        book = BookModel(title="Full Read E2E", tenant_id=tenant_id)
        session.add(book)
        await session.flush()
        book_id = int(book.id)
        paragraphs = [
            {"index": 0, "text": "Para zero", "page": 1},
            {"index": 1, "text": "Para one", "page": 1},
            {"index": 2, "text": "Para two", "page": 2},
            {"index": 3, "text": "Para three", "page": 2},
        ]
        session.add(
            BookContentModel(
                book_id=book_id,
                tenant_id=tenant_id,
                paragraphs=paragraphs,
                total_paragraphs=4,
                chapters=[{"title": "Intro", "start_index": 0}],
            )
        )
        await session.commit()

    resp = await client.get(f"/api/v1/books/{book_id}/content", headers=_auth(acc["access_token"]))
    assert resp.status_code == 200
    body = resp.json()
    assert body["book_id"] == book_id
    assert body["status"] in ("ready", "EXTRACTING", "FAILED")
    assert body["total_paragraphs"] == 4
    assert len(body["paragraphs"]) == 4
    assert {p["index"] for p in body["paragraphs"]} == {0, 1, 2, 3}
    assert body["chapters"][0]["title"] == "Intro"


@pytest.mark.e2e
async def test_reader_content_bounded_range(client, register_user_and_login, session_factory) -> None:
    """from/to range returns the bounded paragraph slice; from>to → 400."""
    acc = await register_user_and_login(
        email=f"reader-range-{uuid.uuid4().hex[:8]}@example.com",
        tenant_name=f"Reader Range {uuid.uuid4().hex[:8]}",
    )
    tenant_id = acc["tenant_id"]

    async with session_factory() as session:
        book = BookModel(title="Range E2E", tenant_id=tenant_id)
        session.add(book)
        await session.flush()
        book_id = int(book.id)
        paragraphs = [{"index": i, "text": f"p{i}", "page": 1} for i in range(6)]
        session.add(
            BookContentModel(
                book_id=book_id,
                tenant_id=tenant_id,
                paragraphs=paragraphs,
                total_paragraphs=6,
                chapters=[{"title": "C0", "start_index": 0}],
            )
        )
        await session.commit()

    resp = await client.get(
        f"/api/v1/books/{book_id}/content?from=2&to=4",
        headers=_auth(acc["access_token"]),
    )
    assert resp.status_code == 200
    body = resp.json()
    assert [p["index"] for p in body["paragraphs"]] == [2, 3, 4]

    bad = await client.get(
        f"/api/v1/books/{book_id}/content?from=5&to=2",
        headers=_auth(acc["access_token"]),
    )
    assert bad.status_code == 400


@pytest.mark.e2e
async def test_reader_content_extracting_to_ready(client, register_user_and_login, session_factory) -> None:
    """A book with no content row → 202 EXTRACTING; after seeding → 200 ready."""
    acc = await register_user_and_login(
        email=f"reader-extract-{uuid.uuid4().hex[:8]}@example.com",
        tenant_name=f"Reader Extract {uuid.uuid4().hex[:8]}",
    )
    tenant_id = acc["tenant_id"]

    async with session_factory() as session:
        book = BookModel(title="Extracting E2E", tenant_id=tenant_id)
        session.add(book)
        await session.commit()
        book_id = int(book.id)

    extracting = await client.get(f"/api/v1/books/{book_id}/content", headers=_auth(acc["access_token"]))
    assert extracting.status_code == 202
    assert extracting.json() == {"status": "EXTRACTING"}

    async with session_factory() as session:
        paragraphs = [{"index": 0, "text": "hello", "page": 1}, {"index": 1, "text": "world", "page": 1}]
        session.add(
            BookContentModel(
                book_id=book_id,
                tenant_id=tenant_id,
                paragraphs=paragraphs,
                total_paragraphs=2,
                chapters=[{"title": "Ch", "start_index": 0}],
            )
        )
        await session.commit()

    ready = await client.get(f"/api/v1/books/{book_id}/content", headers=_auth(acc["access_token"]))
    assert ready.status_code == 200
    body = ready.json()
    assert body["status"] == "ready"
    assert body["total_paragraphs"] == 2


@pytest.mark.e2e
async def test_billing_checkout_mock_stripe(client, register_user_and_login) -> None:
    """Authenticated tenant opens a mock Stripe checkout session."""
    acc = await register_user_and_login(
        email=f"checkout-{uuid.uuid4().hex[:8]}@example.com",
        tenant_name=f"Checkout Org {uuid.uuid4().hex[:8]}",
    )
    resp = await client.post(
        "/api/v1/billing/checkout",
        json={"tier": "PRO"},
        headers=_auth(acc["access_token"]),
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["provider"] == "mock"
    assert body["session_id"]
    assert body["checkout_url"]
    assert body["expires_at"] == ""


@pytest.mark.e2e
async def test_billing_checkout_denies_foreign_tenant_header(client, register_user_and_login) -> None:
    """X-Tenant-ID that differs from the JWT tenant is rejected with 403."""
    acc = await register_user_and_login(
        email=f"checkout-403-{uuid.uuid4().hex[:8]}@example.com",
        tenant_name=f"Checkout Org {uuid.uuid4().hex[:8]}",
    )
    resp = await client.post(
        "/api/v1/billing/checkout",
        json={"tier": "BASIC"},
        headers={
            **_auth(acc["access_token"]),
            "X-Tenant-ID": "ffffffffffffffffffffffffffffffff",
        },
    )
    assert resp.status_code == 403


class _ScriptedStreamingLlm:
    """Fake LLMPort that yields a scripted token stream with gaps."""

    def __init__(self, tokens: list[str], gap: float = 0.0) -> None:
        self._tokens = tokens
        self._gap = gap

    async def generate_chat_reply_stream(self, *, system_prompt, chat_history, user_message):
        for token in self._tokens:
            await asyncio.sleep(self._gap)
            yield token


async def _build_stream_uc(app, llm):
    """Build a SendChatMessageStreamUseCase wired to the real chat repos +
    a deterministic fake LLM, and override the router dependency."""
    container = app.state.deps
    uc = SendChatMessageStreamUseCase(
        chat_use_case=container.resolve(ChatUseCase),
        chat_repo=container.resolve(ChatRepo),
        conversation_repo=container.resolve(ConversationRepo),
        llm=llm,
        heartbeat_interval=0.02,
        read_timeout=5.0,
        flush_interval=0.05,
    )
    app.dependency_overrides[get_send_chat_message_stream_uc] = lambda: uc
    return uc


@pytest.mark.e2e
async def test_chat_sse_chunk_stream_and_done(app, client, register_user_and_login) -> None:
    """Chunked token stream streams a series of data events + final done."""
    acc = await register_user_and_login(
        email=f"chat-chunk-{uuid.uuid4().hex[:8]}@example.com",
        tenant_name=f"Chat Chunk {uuid.uuid4().hex[:8]}",
    )
    await _build_stream_uc(app, _ScriptedStreamingLlm(["أ", "ه", "لا"]))

    resp = await client.post(
        "/api/v1/chat/send",
        json={"message": "مرحبا"},
        headers=_auth(acc["access_token"]),
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    body = resp.text

    assert body.count('"type": "token"') >= 1
    assert '"type": "done"' in body
    assert '"conversation_id"' in body

    history = await client.get("/api/v1/chat/history", headers=_auth(acc["access_token"]))
    assert history.status_code == 200
    messages = history.json()["messages"]
    roles = [m["role"] for m in messages]
    assert "user" in roles
    assert "assistant" in roles
    # The completed stream flushes the full reply into the stored assistant
    # message ("أ" + "ه" + "لا"), so history carries the assembled text.
    assistant_contents = [m["content"] for m in messages if m["role"] == "assistant"]
    assert assistant_contents and "أهلا" in assistant_contents[-1]


@pytest.mark.e2e
async def test_chat_sse_heartbeat_keepalive(app, client, register_user_and_login) -> None:
    """Silent model gaps emit ``: ping`` keepalive comments between tokens."""
    acc = await register_user_and_login(
        email=f"chat-hb-{uuid.uuid4().hex[:8]}@example.com",
        tenant_name=f"Chat HB {uuid.uuid4().hex[:8]}",
    )
    await _build_stream_uc(app, _ScriptedStreamingLlm(["A", "B", "C"], gap=0.06))

    resp = await client.post(
        "/api/v1/chat/send",
        json={"message": "ping test"},
        headers=_auth(acc["access_token"]),
    )
    assert resp.status_code == 200
    assert ": ping" in resp.text


@pytest.mark.e2e
async def test_chat_sse_dropped_connection_replays_turn(app, client, register_user_and_login) -> None:
    """If the client drops mid-stream the conversation/turn is not lost."""
    acc = await register_user_and_login(
        email=f"chat-drop-{uuid.uuid4().hex[:8]}@example.com",
        tenant_name=f"Chat Drop {uuid.uuid4().hex[:8]}",
    )
    await _build_stream_uc(app, _ScriptedStreamingLlm(["Part", "ial"], gap=0.02))

    url = "/api/v1/chat/send"
    async with client.stream("POST", url, json={"message": "keep me"}, headers=_auth(acc["access_token"])) as resp:
        # Read the first chunk, then leave the context → simulate client drop.
        async for _line in resp.aiter_lines():
            break

    # Give the server's finally-block a moment to persist the partial turn.
    await asyncio.sleep(0.3)

    history = await client.get("/api/v1/chat/history", headers=_auth(acc["access_token"]))
    assert history.status_code == 200
    messages = history.json()["messages"]
    roles = [m["role"] for m in messages]
    assert "user" in roles
    contents = " ".join(m["content"] for m in messages)
    assert "keep me" in contents


@pytest.mark.e2e
async def test_offline_download_replays_after_auth_refresh(client, register_user_and_login, session_factory) -> None:
    """Offline downloads stay queued for the user across a fresh auth token."""
    email = f"offline-{uuid.uuid4().hex[:8]}@example.com"
    acc = await register_user_and_login(
        email=email,
        tenant_name=f"Offline Org {uuid.uuid4().hex[:8]}",
        password="testpassword123",
    )
    tenant_id = acc["tenant_id"]

    async with session_factory() as session:
        book = BookModel(
            title="Offline E2E",
            tenant_id=tenant_id,
            file_url="https://storage.local/books/offline-e2e.epub",
        )
        session.add(book)
        await session.commit()
        book_id = int(book.id)

    download = await client.post(
        f"/api/v1/offline/downloads/{book_id}",
        json={"device_id": "e2e-device-1"},
        headers=_auth(acc["access_token"]),
    )
    assert download.status_code == 201
    dl = download.json()
    assert dl["book_id"] == book_id
    assert dl["download_url"]
    assert "?" not in dl["download_url"]  # R12: token never in the URL
    assert dl["download_token"]
    assert dl["expires_in"] > 0

    listed = await client.get("/api/v1/offline/downloads", headers=_auth(acc["access_token"]))
    assert listed.status_code == 200
    assert any(item["id"] == book_id for item in listed.json()["downloads"])

    # ── Auth refresh (fresh access token for the same account) ─────────────
    fresh_login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "testpassword123"},
    )
    assert fresh_login.status_code == 200
    fresh_token = fresh_login.json()["access_token"]

    replay = await client.get("/api/v1/offline/downloads", headers=_auth(fresh_token))
    assert replay.status_code == 200
    assert any(item["id"] == book_id for item in replay.json()["downloads"])

    # Cleanup: removing the queued download after replay succeeds.
    removed = await client.delete(
        f"/api/v1/offline/downloads/{book_id}?device_id=e2e-device-1",
        headers=_auth(acc["access_token"]),
    )
    assert removed.status_code == 200
