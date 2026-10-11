"""Outbound Port — Large-Language-Model Gateway.

application/ports/external/llm_port.py
──────────────────────────────────────────────────────────────────────────────

Defines the *pure async interface* that any LLM adapter must satisfy.
Implementations live in ``infrastructure/adapters/`` and may target
Groq, Gemini, OpenAI, a local Ollama server, or a stub for testing.

Phase 4 changes
───────────────
* 🟡 Fixed missing generic parameter on ``chat_history`` (audit line 66):
  now typed as ``list[ChatTurn]`` where ``ChatTurn = dict[str, str]`` so
  Mypy --strict no longer flags a bare ``dict``.
* ☠️ DC-Cluster 6 — ``extract_search_intent`` and ``summarize_book`` are
  formally canonical port methods (consumed by Phase 6
  ``chat_use_case`` recommendation route and Phase 15
  ``_format_book_card``).
* 🔴 C-1 prep: this port now exposes every method ``ChatUseCase`` and the
  recommendation/summary flows need, so Phase 6 can drop the direct
  ``infrastructure.adapters.groq_adapter`` import and depend on
  ``LLMPort`` only.

Design decisions
────────────────
* All methods are **async**: LLM calls are always I/O-bound and must
  never block the event loop.

* Returns ``Result[str, AppError]`` — the happy path is a plain string
  (the model's reply); infrastructure errors are expressed as typed
  ``AppError`` values so callers can react without catching exceptions.

* Chat history is ``list[ChatTurn]`` with the canonical OpenAI/Groq
  shape ``{"role": "user"|"assistant"|"system", "content": "…"}`` so
  adapters can forward it to any OpenAI-compatible API without an
  intermediate mapping.

* ``extract_search_intent`` is a *separate method* rather than a
  ``generate_chat_reply`` wrapper so that:
  (a) adapters can use a cheaper / faster model for intent extraction,
      and
  (b) callers are not forced to construct a full chat history for a
      simple classification call.

* ``summarize_book`` is a dedicated method for fast book summarisation
  so adapters can tune model, temperature, and ``max_tokens``
  independently from the conversational chat path.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol, runtime_checkable

from shared.errors import AppError
from shared.result import Result

__all__ = ["ChatTurn", "LLMPort"]


# ── Type alias ────────────────────────────────────────────────────────────────
#
# A single conversational turn in OpenAI/Groq message format.  Both keys
# (``role`` and ``content``) are strings, so ``dict[str, str]`` is the precise
# type and resolves the audit's "missing generics" finding at line 66.
ChatTurn = dict[str, str]


@runtime_checkable
class LLMPort(Protocol):
    """Outbound port for Large-Language-Model interactions.

    Implementations
    ───────────────
    ``infrastructure.adapters.groq_adapter.GroqAdapter``
        Production adapter backed by the Groq Cloud async client.

    ``infrastructure.adapters.gemini_adapter.GeminiAdapter``
        Production adapter backed by the Google Gemini API
        (registered as fallback provider in Phase 13).

    ``tests.fakes.fake_llm.FakeLLM``
        Deterministic stub returning pre-configured strings for unit
        tests.
    """

    # ──────────────────────────────────────────────────────────────────────
    # Conversational reply
    # ──────────────────────────────────────────────────────────────────────

    async def generate_chat_reply(
        self,
        system_prompt: str,
        chat_history: list[ChatTurn],
        user_message: str,
    ) -> Result[str, AppError]:
        """Generate a conversational reply for a multi-turn dialogue.

        The adapter is responsible for prepending *system_prompt* as a
        ``{"role": "system", "content": system_prompt}`` entry and
        appending the new ``{"role": "user", "content": user_message}``
        turn before sending the full context to the model.

        Parameters
        ----------
        ──────────
        system_prompt:
            High-level instructions that shape the model's persona and
            constraints for this conversation.
        chat_history:
            Ordered list of previous turns in OpenAI message format::

                [
                    {"role": "user",      "content": "Hello"},
                    {"role": "assistant", "content": "Hi! How can I help?"},
                    ...
                ]

            May be empty for the first turn.
        user_message:
            The latest user utterance to respond to.

        Returns
        -------
        ───────
        ``Ok(str)``
            The model's generated reply, stripped of leading / trailing
            whitespace.

        ``Err(AppError)``
            - ``AppError.UNAVAILABLE``  — LLM service timed out or is
              unreachable.
            - ``AppError.RATE_LIMITED`` — upstream API throttled this
              client.
            - ``AppError.EXTERNAL_ERROR`` — API returned an error response
              (invalid request, unexpected status code, etc.).
            - ``AppError.INTERNAL``     — unexpected, non-retryable
              failure.

        """
        ...

    def generate_chat_reply_stream(
        self,
        system_prompt: str,
        chat_history: list[ChatTurn],
        user_message: str,
    ) -> AsyncIterator[str]:
        """Generate a conversational reply, yielding tokens as they arrive.

        Adapters that support streaming should implement this method
        directly.  Adapters that *don't* should fall back to calling
        :meth:`generate_chat_reply` and yielding the full result as a
        single token.

        The caller is responsible for accumulating the yielded strings
        into the complete reply.

        Parameters
        ----------
        ──────────
        system_prompt:
            High-level instructions that shape the model's persona and
            constraints for this conversation.
        chat_history:
            Ordered list of previous turns in OpenAI message format.
        user_message:
            The latest user utterance to respond to.

        Yields
        ------
        ──────
        ``str``
            Individual tokens / word fragments as produced by the
            upstream LLM streaming API.

        """
        ...

    # ──────────────────────────────────────────────────────────────────────
    # Intent extraction (lightweight classification)
    # ──────────────────────────────────────────────────────────────────────

    async def extract_search_intent(
        self,
        user_message: str,
    ) -> Result[str, AppError]:
        """Classify *user_message* into a structured search-intent label.

        Adapters may use a smaller / faster model than
        :meth:`generate_chat_reply`.  The expected return value is a
        short machine-readable label (e.g. ``"TITLE_ONLY"``,
        ``"AUTHOR_ONLY"``, ``"BROAD"``), chosen from the
        :class:`~domain.services.search_intent.SearchIntent` vocabulary.

        Parameters
        ----------
        ──────────
        user_message:
            Raw user input to classify.

        Returns
        -------
        ───────
        ``Ok(str)``
            A SearchIntent member name as a string.

        ``Err(AppError)``
            - ``AppError.UNAVAILABLE``    — timeout or connectivity failure.
            - ``AppError.RATE_LIMITED``   — upstream API throttled.
            - ``AppError.EXTERNAL_ERROR`` — API-level error (malformed
              response, etc.).
            - ``AppError.INTERNAL``       — unexpected, non-retryable
              failure.

        Notes
        -----
        ─────
        Phase 6 ``chat_use_case`` calls this method on the recommendation
        and search routes, replacing the parallel rule-based duplicate.
        Callers SHOULD validate the returned label against the
        ``SearchIntent`` enum before use; an unknown label MUST be
        treated as ``BROAD`` rather than as an error — adapters do not
        guarantee exhaustive enum coverage on every model release.

        """
        ...

    # ──────────────────────────────────────────────────────────────────────
    # Book summarisation (dedicated fast path)
    # ──────────────────────────────────────────────────────────────────────

    async def summarize_book(
        self,
        title: str,
        author: str,
        description: str,
        language: str = "ar",
    ) -> Result[str, AppError]:
        """Generate a concise, reader-friendly summary for a library book.

        This is a **dedicated fast path** — adapters should use a low
        temperature and a capped ``max_tokens`` (≈ 200) so responses
        arrive quickly and stay focused.

        The *language* parameter allows the adapter to instruct the
        model to reply in the correct script (Arabic vs. English)
        without the caller having to embed that instruction in a system
        prompt.

        Parameters
        ----------
        ──────────
        title:
            The book's title (Arabic or English).
        author:
            The primary author's name.
        description:
            A raw description / blurb to be condensed.  May be empty
            when the book record has no description — the adapter
            should still attempt a summary based on title + author
            alone.
        language:
            ISO 639-1 code of the desired reply language (``"ar"`` or
            ``"en"``).  Defaults to ``"ar"`` to match the primary
            corpus.

        Returns
        -------
        ───────
        ``Ok(str)``
            A 2–4 sentence summary, stripped of whitespace.

        ``Err(AppError)``
            - ``AppError.UNAVAILABLE``    — timeout or connectivity failure.
            - ``AppError.RATE_LIMITED``   — upstream API throttled.
            - ``AppError.EXTERNAL_ERROR`` — API-level error (malformed
              response, unexpected status, etc.).
            - ``AppError.INTERNAL``       — unexpected, non-retryable
              failure.

        Notes
        -----
        ─────
        Consumed by Phase 15 ``chat_handler._format_book_card`` to
        render rich book cards in the conversational UI.

        """
        ...

    # ──────────────────────────────────────────────────────────────────────
    # Translation (F6.4)
    # ──────────────────────────────────────────────────────────────────────

    async def translate_text(
        self,
        text: str,
        target_language: str,
        source_language: str | None = None,
    ) -> Result[str, AppError]:
        """Translate *text* into *target_language*.

        Parameters
        ----------
        text:
            The source text to translate.
        target_language:
            ISO 639-1 code of the desired output language (``"ar"`` or
            ``"en"``).
        source_language:
            Optional ISO 639-1 code of the source language. When omitted
            the adapter instructs the model to auto-detect.

        Returns
        -------
        ``Ok(str)``
            The translated text, stripped of leading/trailing whitespace.

        ``Err(AppError)``
            - ``AppError.UNAVAILABLE``    — timeout or connectivity failure.
            - ``AppError.RATE_LIMITED``   — upstream API throttled.
            - ``AppError.EXTERNAL_ERROR`` — API-level error.
            - ``AppError.INTERNAL``       — unexpected failure.
        """
        ...
