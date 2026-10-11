"""LLM Gateway — runtime fallback, retry, circuit-breaker, and metrics.

Wraps a primary and fallback ``LLMPort`` adapter so that transient provider
failures are handled transparently:

1. **Retry**: a single automatic retry on retryable errors (``UNAVAILABLE``,
   ``RATE_LIMITED``, ``EXTERNAL_ERROR``).
2. **Runtime fallback**: if the primary fails after retry, the call is
   forwarded to the fallback adapter (e.g. Groq → Gemini).
3. **Circuit‑breaker**: after *threshold* consecutive failures the primary is
   skipped for *cooldown_seconds*, degrading fast instead of hanging.
4. **Metrics**: Prometheus counters and histograms for call volume, latency,
   errors, and fallback activations.
"""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable

from application.ports.external.llm_port import ChatTurn, LLMPort
from shared.errors import AppError
from shared.result import Err, Ok, Result
from shared.tracing import get_tracer, span

_LLM_TRACER = get_tracer("bayan.llm")

try:
    from prometheus_client import Counter, Histogram
except ImportError:
    Counter = None  # type: ignore[assignment, misc]
    Histogram = None  # type: ignore[assignment, misc]

_LLM_CALLS: Counter | None
_LLM_DURATION: Histogram | None
_LLM_FALLBACK: Counter | None
_LLM_TOKENS: Counter | None

if Counter is not None and Histogram is not None:
    _LLM_CALLS = Counter(
        "bayan_llm_calls_total",
        "LLM call count by provider, method, and outcome",
        labelnames=["provider", "method", "outcome"],
    )
    _LLM_DURATION = Histogram(
        "bayan_llm_duration_seconds",
        "LLM call latency in seconds",
        labelnames=["provider", "method"],
        buckets=(0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 20.0, 30.0),
    )
    _LLM_FALLBACK = Counter(
        "bayan_llm_fallback_total",
        "Number of calls routed to the fallback provider",
        labelnames=["method"],
    )
    _LLM_TOKENS = Counter(
        "bayan_llm_tokens_total",
        "Token usage by provider, method, and token type",
        labelnames=["provider", "method", "token_type"],
    )
else:
    _LLM_CALLS = None
    _LLM_DURATION = None
    _LLM_FALLBACK = None
    _LLM_TOKENS = None

logger = logging.getLogger(__name__)


class LlmGateway(LLMPort):
    """Gateway that decorates a primary and fallback LLM adapter.

    Parameters
    ----------
    primary:
        The preferred LLM adapter (e.g. ``GroqAdapter``).
    fallback:
        The secondary LLM adapter used when *primary* fails (e.g. ``GeminiAdapter``).
    circuit_breaker_threshold:
        Consecutive failures before the primary is skipped.
    circuit_breaker_cooldown:
        Seconds to wait before trying the primary again after a trip.
    """

    def __init__(
        self,
        primary: LLMPort,
        fallback: LLMPort | None = None,
        *,
        circuit_breaker_threshold: int = 3,
        circuit_breaker_cooldown: float = 30.0,
    ) -> None:
        self._primary = primary
        self._fallback = fallback
        self._threshold = circuit_breaker_threshold
        self._cooldown = circuit_breaker_cooldown

        self._consecutive_failures: int = 0
        self._last_trip_time: float = 0.0

    # ── Public: LLMPort protocol ──────────────────────────────

    async def generate_chat_reply(
        self,
        system_prompt: str,
        chat_history: list[ChatTurn],
        user_message: str,
    ) -> Result[str, AppError]:
        return await self._call(
            "generate_chat_reply",
            self._primary.generate_chat_reply,
            self._fallback and self._fallback.generate_chat_reply,  # type: ignore[arg-type]
            system_prompt,
            chat_history,
            user_message,
        )

    async def generate_chat_reply_stream(
        self,
        system_prompt: str,
        chat_history: list[ChatTurn],
        user_message: str,
    ) -> AsyncIterator[str]:
        if not self._circuit_is_open():
            try:
                async for token in self._primary.generate_chat_reply_stream(system_prompt, chat_history, user_message):
                    self._consecutive_failures = 0
                    yield token
                return
            except (TimeoutError, StopAsyncIteration):
                logger.exception("[LlmGateway] generate_chat_reply_stream primary failed")
                self._consecutive_failures += 1
                if self._consecutive_failures >= self._threshold:
                    self._last_trip_time = time.monotonic()

        if self._fallback is not None:
            try:
                async for token in self._fallback.generate_chat_reply_stream(system_prompt, chat_history, user_message):
                    yield token
                return
            except Exception:
                logger.exception("[LlmGateway] generate_chat_reply_stream fallback failed")

        # F8: yield an explicit error marker instead of silently ending the
        # stream so the client knows generation failed mid-way.
        yield "[GENERATION_ERROR]"

    async def extract_search_intent(
        self,
        user_message: str,
    ) -> Result[str, AppError]:
        return await self._call(
            "extract_search_intent",
            self._primary.extract_search_intent,
            self._fallback and self._fallback.extract_search_intent,  # type: ignore[arg-type]
            user_message,
        )

    async def summarize_book(
        self,
        title: str,
        author: str,
        description: str,
        language: str = "ar",
    ) -> Result[str, AppError]:
        return await self._call(
            "summarize_book",
            self._primary.summarize_book,
            self._fallback and self._fallback.summarize_book,  # type: ignore[arg-type]
            title,
            author,
            description,
            language,
        )

    async def translate_text(
        self,
        text: str,
        target_language: str,
        source_language: str | None = None,
    ) -> Result[str, AppError]:
        return await self._call(
            "translate_text",
            self._primary.translate_text,
            self._fallback and self._fallback.translate_text,  # type: ignore[arg-type]
            text,
            target_language,
            source_language,
        )

    # ── Internal ──────────────────────────────────────────────

    async def _call(
        self,
        method: str,
        primary_fn: Callable[..., Awaitable[Result[str, AppError]]],
        fallback_fn: Callable[..., Awaitable[Result[str, AppError]]] | None,
        *args: object,
    ) -> Result[str, AppError]:
        provider = await self._try_primary(method, primary_fn, *args)
        if isinstance(provider, Ok):
            return provider

        if fallback_fn is not None:
            logger.warning("[LlmGateway] %s — falling back to secondary provider.", method)
            if _LLM_FALLBACK is not None:
                _LLM_FALLBACK.labels(method=method).inc()
            return await self._try_fallback(method, fallback_fn, *args)

        return provider  # Return the primary error when no fallback is configured.

    async def _try_primary(
        self, method: str, fn: Callable[..., Awaitable[Result[str, AppError]]], *args: object
    ) -> Result[str, AppError]:
        if self._circuit_is_open():
            logger.info(
                "[LlmGateway] Circuit open for primary — skipping. (failures=%d, cooldown=%.0fs)",
                self._consecutive_failures,
                self._cooldown,
            )
            return Err(AppError.UNAVAILABLE)

        result = await self._do_call("primary", method, fn, *args)

        if isinstance(result, Ok):
            self._consecutive_failures = 0
            return result

        self._consecutive_failures += 1
        if self._consecutive_failures >= self._threshold:
            self._last_trip_time = time.monotonic()
            logger.warning(
                "[LlmGateway] Circuit breaker TRIPPED after %d consecutive failures.", self._consecutive_failures
            )

        # Retry once on retryable errors.
        if self._is_retryable(result.unwrap_err()):
            logger.info("[LlmGateway] Retrying primary (attempt 2) …")
            result = await self._do_call("primary", method, fn, *args)
            if isinstance(result, Ok):
                self._consecutive_failures = 0
                return result
            self._consecutive_failures += 1

        return result

    async def _try_fallback(
        self, method: str, fn: Callable[..., Awaitable[Result[str, AppError]]], *args: object
    ) -> Result[str, AppError]:
        return await self._do_call("fallback", method, fn, *args)

    async def _do_call(
        self,
        provider: str,
        method: str,
        fn: Callable[..., Awaitable[Result[str, AppError]]],
        *args: object,
    ) -> Result[str, AppError]:
        start = time.monotonic()
        with span(
            _LLM_TRACER,
            f"llm.{method}",
            {"llm.provider": provider, "llm.method": method},
        ) as s:
            try:
                result = await fn(*args)
                elapsed = time.monotonic() - start
                outcome = "ok" if isinstance(result, Ok) else "error"
                _record_metric(provider, method, outcome, elapsed)
                s.set_attribute("llm.outcome", outcome)
                s.set_attribute("llm.duration_ms", round(elapsed * 1000, 1))
                if isinstance(result, Err):
                    s.set_attribute("llm.error", result.unwrap_err().name)
                return result
            except (TimeoutError, OSError):
                elapsed = time.monotonic() - start
                logger.exception("[LlmGateway] %s/%s raised unexpectedly after %.2fs:", provider, method, elapsed)
                _record_metric(provider, method, "exception", elapsed)
                s.set_attribute("llm.outcome", "exception")
                s.set_attribute("llm.duration_ms", round(elapsed * 1000, 1))
                s.record_exception(TimeoutError)
                return Err(AppError.INTERNAL)

    def _circuit_is_open(self) -> bool:
        if self._consecutive_failures < self._threshold:
            return False
        if time.monotonic() - self._last_trip_time > self._cooldown:
            self._consecutive_failures = 0
            return False
        return True

    @staticmethod
    def _is_retryable(err: AppError) -> bool:
        return err in (AppError.UNAVAILABLE, AppError.RATE_LIMITED, AppError.EXTERNAL_ERROR)


def _record_metric(provider: str, method: str, outcome: str, elapsed: float) -> None:
    if _LLM_CALLS is not None:
        _LLM_CALLS.labels(provider=provider, method=method, outcome=outcome).inc()
    if _LLM_DURATION is not None:
        _LLM_DURATION.labels(provider=provider, method=method).observe(elapsed)


def record_llm_tokens(
    provider: str,
    method: str,
    prompt_tokens: int,
    completion_tokens: int,
) -> None:
    if _LLM_TOKENS is not None:
        _LLM_TOKENS.labels(provider=provider, method=method, token_type="prompt").inc(prompt_tokens)  # noqa: S106
        _LLM_TOKENS.labels(provider=provider, method=method, token_type="completion").inc(completion_tokens)  # noqa: S106
        _LLM_TOKENS.labels(provider=provider, method=method, token_type="total").inc(prompt_tokens + completion_tokens)  # noqa: S106
