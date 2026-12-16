"""infrastructure/adapters/_scraper_base.py.

──────────────────────────────────────────────────────────────────────────────
Common Base for Scraper Adapters – Nuclear-Fallback Edition.

... (الشرح الأصلي كما هو، لم يتغير)
"""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time
from collections.abc import Mapping, MutableMapping
from dataclasses import dataclass
from typing import Any, Final, cast

import httpx
from prometheus_client import Counter

from shared.errors import AppError
from shared.result import Err, Ok, Result
from shared.scraper_helpers import is_cloudflare_challenge

try:
    from curl_cffi import requests as _curl_requests
except ImportError:  # pragma: no cover
    _curl_requests = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

__all__ = ["BaseScraperAdapter", "FetchResult"]

# Prometheus metric for scraper retries (standard → nuclear fallback).
_SCRAPER_RETRIES = Counter(
    "bayan_scraper_retries_total",
    "Scraper retry count by source (standard → nuclear fallback)",
    labelnames=["source"],
)

# ══════════════════════════════════════════════════════════════════════════════
# Tunables (Final)
# ══════════════════════════════════════════════════════════════════════════════

_DEFAULT_TIMEOUT: Final[float] = 15.0
_DEFAULT_MAX_DOWNLOAD: Final[int] = 200 * 1024 * 1024  # 200 MB
_NUCLEAR_TTL_SECONDS: Final[float] = 600.0  # 10 minutes
_DOWNLOAD_TIMEOUT_X: Final[float] = 4.0

_IMPERSONATE_PROFILES: Final[tuple[str, ...]] = (
    "chrome120",
    "chrome110",
    "edge101",
    "safari17_0",
)

_BASE_HEADERS: Final[dict[str, str]] = {
    "User-Agent": ("Mozilla/5.0 (X11; Linux x86_64; rv:124.0) Gecko/20100101 Firefox/124.0"),
    "Accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8"),
    "Accept-Language": "ar,en-US;q=0.9,en;q=0.8",
    "Accept-Encoding": "gzip, deflate, br",
    "DNT": "1",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
}


# ══════════════════════════════════════════════════════════════════════════════
# Unified response container
# ══════════════════════════════════════════════════════════════════════════════


@dataclass(frozen=True, slots=True)
class FetchResult:
    status_code: int
    text: str
    content: bytes
    headers: Mapping[str, str]
    final_url: str

    def json(self) -> object:
        try:
            return json.loads(self.text)
        except (ValueError, TypeError) as exc:
            logger.debug("FetchResult.json: parse failure — %s", exc)
            return None


# ══════════════════════════════════════════════════════════════════════════════
# HTTP status → Result mapper  (PHASE 1 FIX: was referenced but undefined)
# ══════════════════════════════════════════════════════════════════════════════


def _map_status_to_result(
    *,
    status_code: int,
    text: str,
    content: bytes,
    headers: Mapping[str, str],
    final_url: str,
    source_name: str,
) -> Result[FetchResult, AppError]:
    """Translate a raw HTTP response into ``Result[FetchResult, AppError]``.

    Used by both :meth:`BaseScraperAdapter._standard_get` and
    :meth:`BaseScraperAdapter._nuclear_get` so the status-code mapping
    lives in exactly one place.
    """
    if 200 <= status_code < 300:
        return Ok(
            FetchResult(
                status_code=status_code,
                text=text,
                content=content,
                headers=headers,
                final_url=final_url,
            )
        )

    if status_code == 404:
        logger.info("[%s] 404 not found for %s", source_name, final_url)
        return Err(AppError.NOT_FOUND)

    if status_code in (429, 403, 503):
        logger.info(
            "[%s] throttled/blocked status=%d for %s",
            source_name,
            status_code,
            final_url,
        )
        return Err(AppError.RATE_LIMITED)

    if 500 <= status_code < 600:
        logger.info(
            "[%s] upstream %d for %s",
            source_name,
            status_code,
            final_url,
        )
        return Err(AppError.UNAVAILABLE)

    # Any other 4xx
    logger.info(
        "[%s] unexpected status=%d for %s",
        source_name,
        status_code,
        final_url,
    )
    return Err(AppError.EXTERNAL_ERROR)


# ══════════════════════════════════════════════════════════════════════════════
# Base adapter
# ══════════════════════════════════════════════════════════════════════════════


class BaseScraperAdapter:
    source_name: str = "base"

    def __init__(
        self,
        *,
        timeout: float = _DEFAULT_TIMEOUT,
        max_download_bytes: int = _DEFAULT_MAX_DOWNLOAD,
    ) -> None:
        self._timeout = timeout
        self._max_download_bytes = max_download_bytes
        self._client: httpx.AsyncClient | None = None
        self._nuclear_until: float = 0.0

    async def aclose(self) -> None:
        if self._client is not None and not self._client.is_closed:
            try:
                await self._client.aclose()
            except OSError as exc:
                logger.debug("[%s] aclose error: %s", self.source_name, exc)
            finally:
                self._client = None

    def _default_headers(self) -> MutableMapping[str, str]:
        return dict(_BASE_HEADERS)

    def _http_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                headers=self._default_headers(),
                follow_redirects=True,
                timeout=httpx.Timeout(self._timeout),
                http2=True,
                limits=httpx.Limits(
                    max_connections=20,
                    max_keepalive_connections=10,
                ),
            )
        return self._client

    @property
    def is_nuclear_active(self) -> bool:
        return time.monotonic() < self._nuclear_until

    def _activate_nuclear(self, reason: str) -> None:
        self._nuclear_until = time.monotonic() + _NUCLEAR_TTL_SECONDS
        logger.warning(
            "[%s] 🚀 Nuclear Mode ENGAGED (TTL=%ds) — reason: %s",
            self.source_name,
            int(_NUCLEAR_TTL_SECONDS),
            reason,
        )

    async def _safe_get(
        self,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> Result[FetchResult, AppError]:
        if self.is_nuclear_active:
            return await self._nuclear_get(
                url,
                params=params,
                headers=headers,
                timeout=timeout,
            )

        std_result = await self._standard_get(
            url,
            params=params,
            headers=headers,
            timeout=timeout,
        )

        if std_result.is_ok():
            return std_result

        err = std_result.unwrap_err()
        if err in (AppError.RATE_LIMITED, AppError.UNAVAILABLE):
            _SCRAPER_RETRIES.labels(source=self.source_name).inc()
            self._activate_nuclear(f"standard fetch hit {err.name}")
            return await self._nuclear_get(
                url,
                params=params,
                headers=headers,
                timeout=timeout,
            )

        return std_result

    async def _standard_get(
        self,
        url: str,
        *,
        params: Mapping[str, Any] | None,
        headers: Mapping[str, str] | None,
        timeout: float | None,
    ) -> Result[FetchResult, AppError]:
        eff_timeout = timeout if timeout is not None else self._timeout

        try:
            resp = await asyncio.wait_for(
                self._http_client().get(
                    url,
                    params=dict(params) if params else None,
                    headers=dict(headers) if headers else None,
                ),
                timeout=eff_timeout,
            )
        except TimeoutError:
            logger.info("[%s] httpx timeout for %s", self.source_name, url)
            return Err(AppError.UNAVAILABLE)
        except httpx.ConnectError as exc:
            logger.info("[%s] httpx connect-error: %s", self.source_name, exc)
            return Err(AppError.UNAVAILABLE)
        except httpx.HTTPError as exc:
            logger.info("[%s] httpx http-error: %s", self.source_name, exc)
            return Err(AppError.UNAVAILABLE)

        body_sample = resp.text[:4000] if resp.text else ""
        if resp.status_code in (200, 403) and is_cloudflare_challenge(body_sample):
            logger.info(
                "[%s] Cloudflare challenge in body (status=%d) for %s",
                self.source_name,
                resp.status_code,
                url,
            )
            return Err(AppError.RATE_LIMITED)

        return _map_status_to_result(
            status_code=resp.status_code,
            text=resp.text,
            content=resp.content,
            headers=dict(resp.headers),
            final_url=str(resp.url),
            source_name=self.source_name,
        )

    async def _nuclear_get(
        self,
        url: str,
        *,
        params: Mapping[str, Any] | None,
        headers: Mapping[str, str] | None,
        timeout: float | None,
    ) -> Result[FetchResult, AppError]:
        if _curl_requests is None:
            logger.warning(
                "[%s] curl_cffi is not installed/available — skipping Nuclear fallback (source remains isolated).",
                self.source_name,
            )
            return Err(AppError.UNAVAILABLE)

        impersonate = secrets.choice(_IMPERSONATE_PROFILES)
        eff_timeout = (timeout if timeout is not None else self._timeout) * 2
        merged_headers = self._default_headers()
        if headers:
            merged_headers.update(headers)

        logger.debug(
            "[%s] 🚀 Nuclear GET %s (impersonate=%s)",
            self.source_name,
            url,
            impersonate,
        )

        try:
            async with _curl_requests.AsyncSession(
                impersonate=cast(Any, impersonate),
                timeout=eff_timeout,
            ) as session:
                resp = await session.get(
                    url,
                    params=dict(params) if params else None,
                    headers=dict(merged_headers),
                )
        except TimeoutError:
            logger.warning("[%s] Nuclear timeout for %s", self.source_name, url)
            return Err(AppError.UNAVAILABLE)
        except OSError as exc:
            logger.warning("[%s] Nuclear failure: %s", self.source_name, exc)
            return Err(AppError.UNAVAILABLE)

        text_body = getattr(resp, "text", "") or ""
        if resp.status_code in (200, 403) and is_cloudflare_challenge(text_body[:4000]):
            logger.warning(
                "[%s] Cloudflare survived Nuclear Mode for %s",
                self.source_name,
                url,
            )
            return Err(AppError.RATE_LIMITED)

        raw_final_url = getattr(resp, "url", url)
        final_url = str(raw_final_url) if raw_final_url is not None else url

        return _map_status_to_result(
            status_code=resp.status_code,
            text=text_body,
            content=getattr(resp, "content", b"") or b"",
            headers=dict(getattr(resp, "headers", {}) or {}),
            final_url=final_url,
            source_name=self.source_name,
        )

    async def _safe_download(
        self,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> Result[bytes, AppError]:
        """نزّل محتوى ملف مع حارس حجم وتخطيط أخطاء صريح.

        FIX C-11 (hardening)
        ────────────────────
        المسارات جميعها مغطّاة صراحةً — لا يوجد ``return None`` ضمني:
            • Ok(content)         — نجاح (محتوى غير فارغ وضمن الحد الأقصى).
            • Err(NOT_FOUND)      — جسم الاستجابة فارغ.
            • Err(FILE_TOO_LARGE) — الحجم تجاوز ``_max_download_bytes``.
            • Err(*)              — أخطاء HTTP/شبكة مُمرّرة من ``_safe_get``.

        لا ترفع استثناءً أبداً — كل النتائج ملفوفة في ``Result``.
        """
        result = await self._safe_get(
            url,
            params=params,
            headers=headers,
            timeout=self._timeout * _DOWNLOAD_TIMEOUT_X,
        )
        if result.is_err():
            return Err(result.unwrap_err())

        fetched = result.unwrap()
        content = fetched.content

        if not content:
            logger.info("[%s] download empty body for %s", self.source_name, url)
            return Err(AppError.NOT_FOUND)

        if len(content) > self._max_download_bytes:
            logger.warning(
                "[%s] file too large: %d bytes > limit %d for %s",
                self.source_name,
                len(content),
                self._max_download_bytes,
                url,
            )
            return Err(AppError.FILE_TOO_LARGE)  # تم إكمال السطر هنا

        return Ok(content)  # إضافة المسار الناجح الذي كان مفقوداً
