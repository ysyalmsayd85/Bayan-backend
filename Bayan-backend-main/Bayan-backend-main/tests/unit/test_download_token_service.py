"""Unit tests for DownloadTokenService (P1-3) — sign / verify / revoke."""

from __future__ import annotations

import time

import pytest

from application.services.download_token_service import (
    DownloadTokenService,
    DownloadTokenStatus,
)
from shared.ids import BookId, TenantId, UserId, mk_user_id

SECRET = "s" * 32


@pytest.fixture
def service() -> DownloadTokenService:
    return DownloadTokenService(SECRET, ttl_seconds=120)


USER = UserId(mk_user_id())
BOOK = BookId(42)
FILE = "https://files.bayan.app/books/abc.pdf"


class TestIssueVerify:
    async def test_token_round_trip(self, service: DownloadTokenService) -> None:
        token, jti, exp = service.issue(user_id=USER, book_id=BOOK, file_uri=FILE)

        assert token
        assert jti
        assert exp > int(time.time())

        result = await service.verify(token)
        assert result.status is DownloadTokenStatus.VALID
        assert result.token is not None
        assert result.token.user_id == USER
        assert result.token.book_id == BOOK
        assert result.token.file_uri == FILE
        assert result.token.jti == jti

    async def test_tenant_id_carried(self, service: DownloadTokenService) -> None:
        tenant = TenantId("tenant-x")
        token, _, _ = service.issue(user_id=USER, book_id=BOOK, file_uri=FILE, tenant_id=tenant)
        result = await service.verify(token)
        assert result.status is DownloadTokenStatus.VALID
        assert result.token is not None
        assert result.token.tenant_id == tenant

    async def test_invalid_token(self, service: DownloadTokenService) -> None:
        result = await service.verify("not-a-jwt")
        assert result.status is DownloadTokenStatus.INVALID
        assert result.token is None

    async def test_tampered_token(self, service: DownloadTokenService) -> None:
        token, _, _ = service.issue(user_id=USER, book_id=BOOK, file_uri=FILE)
        replacement = "A" if token[-2] != "A" else "B"
        tampered = token[:-2] + replacement + token[-1]
        result = await service.verify(tampered)
        assert result.status is DownloadTokenStatus.INVALID

    async def test_wrong_secret(self) -> None:
        first = DownloadTokenService("a" * 32, ttl_seconds=120)
        second = DownloadTokenService("b" * 32, ttl_seconds=120)
        token, _, _ = first.issue(user_id=USER, book_id=BOOK, file_uri=FILE)
        result = await second.verify(token)
        assert result.status is DownloadTokenStatus.INVALID


class TestExpiry:
    async def test_expired_token(self) -> None:
        svc = DownloadTokenService(SECRET, ttl_seconds=1)
        token, _, _ = svc.issue(user_id=USER, book_id=BOOK, file_uri=FILE)
        # Re-sign with an exp in the past under the same secret.
        import jwt as pyjwt

        now = int(time.time())
        payload = {
            "sub": str(USER),
            "book": int(BOOK),
            "ath": FILE,
            "tenant": None,
            "jti": "j",
            "iat": now - 1000,
            "exp": now - 500,
            "iss": "bayan-download",
            "aud": "bayan-download",
        }
        expired = pyjwt.encode(payload, SECRET, algorithm="HS256")
        assert (await svc.verify(expired)).status is DownloadTokenStatus.EXPIRED
        # sanity: the fresh token is still valid
        assert (await svc.verify(token)).status is DownloadTokenStatus.VALID


class _FakeAsyncRedis:
    """Minimal in-memory stand-in for ``redis.asyncio.Redis`` (KEY/SET/GET)."""

    def __init__(self) -> None:
        self._store: dict[str, bytes] = {}

    def _set(self, key: str, value: str, ex: int) -> None:
        # TTL is accepted but not simulated (tests are short-lived).
        self._store[key] = value.encode()

    async def set(self, key: str, value: str, ex: int) -> None:
        self._set(key, value, ex)

    async def get(self, key: str) -> bytes | None:
        return self._store.get(key)


@pytest.fixture
def shared_redis() -> _FakeAsyncRedis:
    return _FakeAsyncRedis()


class TestRevoke:
    async def test_revoke_invalidates(self, service: DownloadTokenService) -> None:
        token, jti, _ = service.issue(user_id=USER, book_id=BOOK, file_uri=FILE)
        assert (await service.verify(token)).status is DownloadTokenStatus.VALID

        await service.revoke(jti)
        assert (await service.verify(token)).status is DownloadTokenStatus.REVOKED

    async def test_revoke_empty_jti_noop(self, service: DownloadTokenService) -> None:
        # Should not raise.
        await service.revoke("")
        await service.revoke(None)  # type: ignore[arg-type]

    async def test_revoke_cross_worker_via_redis(
        self,
        shared_redis: _FakeAsyncRedis,
    ) -> None:
        # L-5: revoking a token on worker A must invalidate it on worker B when
        # both share the same Redis revocation store.
        worker_a = DownloadTokenService(SECRET, ttl_seconds=120, redis_client=shared_redis)
        worker_b = DownloadTokenService(SECRET, ttl_seconds=120, redis_client=shared_redis)

        token, jti, _ = worker_a.issue(user_id=USER, book_id=BOOK, file_uri=FILE)
        assert (await worker_b.verify(token)).status is DownloadTokenStatus.VALID

        await worker_a.revoke(jti)

        assert (await worker_b.verify(token)).status is DownloadTokenStatus.REVOKED
        assert (await worker_a.verify(token)).status is DownloadTokenStatus.REVOKED
