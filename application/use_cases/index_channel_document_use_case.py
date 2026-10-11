"""Autonomous Channel Indexer — Use Case.

application/use_cases/index_channel_document_use_case.py
──────────────────────────────────────────────────────────────────────────────

BAYAN MIGRATION (Centralized Core — Step 3)
───────────────────────────────────────────
This use case was already application-layer-clean: it depends only on
``BookRepo``, ``BookMetadataPort``, ``CategoryRepo`` and a duck-typed notifier
— it never imported ``TelegramPort``.  The migration changes here are minimal
and additive:

• ``IndexChannelDocumentInput`` gains an optional ``file_url`` so non-Telegram
  intake paths (or a future Telegram→R2 re-uploader) can supply the universal
  storage URL.  The Telegram channel handler keeps supplying ``file_id`` /
  ``file_unique_id`` as the transitional reference.
• ``_persist_new_book`` now writes ``Book.file_url`` (when provided) alongside
  the legacy Telegram identifiers, so the row is downloadable via the
  universal path the instant a URL exists.
• ``_trigger_notifications`` reads the new ``NotifyUsersOutput.pending_count``
  (the notify use case now *resolves* delivery intents rather than sending).

Persisted Arabic content (the auto-archive note / English-file warning written
into ``Book.description``) is intentionally retained — it is stored catalogue
content, not a transient presentation response.
"""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from typing import Final, Protocol, runtime_checkable

from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.category_repo import CategoryRepo
from application.services.categorization_service import (
    CategorizationService,
    ClassificationOutcome,
)
from application.use_cases.notify_user_use_case import (
    NotifyUsersInput,
    NotifyUsersOutput,
)
from domain.entities.book import Book
from domain.services.book_hash import generate_book_hash
from shared.constants import DEFAULT_TENANT_ID
from shared.errors import AppError
from shared.filename_cleaner import extract_book_signal
from shared.ids import BookId
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext
from shared.time_utils import utc_now

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
# Co-located Port + DTO  (use-case-local interface)
# ══════════════════════════════════════════════════════════════════════════════


@dataclass(frozen=True, slots=True)
class BookMetadata:
    """Canonical bibliographic metadata returned by :class:`BookMetadataPort`."""

    title: str
    author: str
    description: str
    language: str = ""


@runtime_checkable
class BookMetadataPort(Protocol):
    """Outbound port for resolving a free-text query into structured metadata."""

    async def get_metadata(
        self,
        query: str,
        *,
        prefer_language: str = "ar",
    ) -> Result[BookMetadata, AppError]:
        """Resolve a free-text *query* into a :class:`BookMetadata` payload."""
        ...


# ══════════════════════════════════════════════════════════════════════════════
# Public DTOs
# ══════════════════════════════════════════════════════════════════════════════


@dataclass(frozen=True, slots=True, kw_only=True)
class IndexChannelDocumentInput:
    """Input DTO assembled by the aiogram channel-listener handler.

    BAYAN MIGRATION: ``file_url`` is optional and defaults to empty.  The
    Telegram channel listener supplies ``file_id`` / ``file_unique_id`` (bytes
    live on Telegram); a future R2-backed intake path may instead supply
    ``file_url`` (the universal HTTPS handle).
    """

    filename: str
    file_id: str
    file_unique_id: str
    file_size_bytes: int
    fallback_category_id: int = 10  # used only when all classifier passes fail
    file_url: str = ""  # universal R2 URL when available

    # Backwards-compatibility alias
    @property
    def category_id(self) -> int:
        """Alias for ``fallback_category_id`` (backward compatibility)."""
        return self.fallback_category_id


@dataclass(frozen=True, slots=True, kw_only=True)
class IndexChannelDocumentOutput:
    """Output DTO returned on successful indexing.

    Phase 23 fields
    ───────────────
    auto_category_id:
        The category id finally chosen for the book.
    category_confident:
        ``True`` when *any* pass returned a confident match.
    matched_via:
        Free-form label describing which fallback level fired.  One of:
          * ``"subcategory"``  — Pass 1 + Pass 2 both fired
          * ``"main"``         — Pass 1 confident, no subcategory
          * ``"full_tree"``    — Pass 1 uncertain, Pass 2 full-tree hit
          * ``"fallback"``     — all passes failed; env default used
    matched_pattern:
        Regex pattern from keyword pass, or matched tokens joined for
        DB pass.  Used for audit / debug.
    is_subcategory:
        ``True`` when the final id is a non-root category.
    """

    book_id: BookId
    was_new: bool
    detected_language: str
    parsed_title: str
    final_title: str
    auto_category_id: int | None = None
    category_confident: bool = False
    matched_via: str = "fallback"
    matched_pattern: str | None = None
    is_subcategory: bool = False


@dataclass(frozen=True, slots=True)
class _ParsedFilename:
    """Output of the filename NLP-mini pipeline."""

    raw_query: str
    final_title: str
    is_english: bool


# ══════════════════════════════════════════════════════════════════════════════
# Constants
# ══════════════════════════════════════════════════════════════════════════════

# Regexes ported verbatim from legacy ``handlers/channel_listener.parse_filename``.
_PART_RE: Final[re.Pattern[str]] = re.compile(
    r"\b(جزء|ج|مجلد|vol|part)\s*[-_]?\s*(\d+)\b",
    re.IGNORECASE,
)
_PDF_TAIL_RE: Final[re.Pattern[str]] = re.compile(r"\.pdf$", re.IGNORECASE)
_ARABIC_RANGE_RE: Final[re.Pattern[str]] = re.compile(r"[\u0600-\u06FF]")
_LATIN_RE: Final[re.Pattern[str]] = re.compile(r"[a-zA-Z]")
_EXPLICIT_EN_RE: Final[re.Pattern[str]] = re.compile(
    r"\b(english|en)\b",
    re.IGNORECASE,
)
_BRACKETS_RE: Final[re.Pattern[str]] = re.compile(r"\[.*?\]|\(.*?\)")
_SEPARATOR_RE: Final[re.Pattern[str]] = re.compile(r"[_.-]")
_STOP_WORDS_RE: Final[re.Pattern[str]] = re.compile(
    r"\b(مترجم|نسخة|طبعة|حصريا|pdf|book|كتاب|edition)\b",
    re.IGNORECASE,
)
_WHITESPACE_RE: Final[re.Pattern[str]] = re.compile(r"\s+")

# Smart Warning prepended to descriptions when the file is English but
# the resolved metadata is Arabic.
_ENGLISH_FILE_WARNING: Final[str] = (
    "⚠️ *ملاحظة:* النسخة المتوفرة للتحميل من هذا الكتاب هي باللغة الأصلية / الإنجليزية.\n\n"
)

# Description max length (preserved from legacy [:400] slice).
_MAX_DESCRIPTION_LEN: Final[int] = 400


# ══════════════════════════════════════════════════════════════════════════════
# Pure helpers (testable in isolation)
# ══════════════════════════════════════════════════════════════════════════════


def _parse_filename(filename: str) -> _ParsedFilename:
    """NLP-mini: clean a Telegram filename and detect its language.

    Ported verbatim from legacy ``parse_filename`` — this only handles
    the FIRST-PASS cleaning needed to get a queryable title for Google
    Books.  The more aggressive cleaning for *classification* is done
    by :func:`shared.filename_cleaner.clean_book_text`.
    """
    name = _PDF_TAIL_RE.sub("", filename)

    part_info = ""
    part_match = _PART_RE.search(name)
    if part_match:
        part_info = f" (الجزء {part_match.group(2)})"

    has_arabic = bool(_ARABIC_RANGE_RE.search(name))
    has_latin = bool(_LATIN_RE.search(name))
    explicit_english = bool(_EXPLICIT_EN_RE.search(name))
    is_english = explicit_english or (has_latin and not has_arabic)

    name = _BRACKETS_RE.sub(" ", name)
    name = _SEPARATOR_RE.sub(" ", name)
    name = _STOP_WORDS_RE.sub("", name)
    clean_name = _WHITESPACE_RE.sub(" ", name).strip()

    return _ParsedFilename(
        raw_query=clean_name,
        final_title=f"{clean_name}{part_info}",
        is_english=is_english,
    )


def _is_pdf(filename: str) -> bool:
    """Return True iff *filename* has a ``.pdf`` extension."""
    return filename.lower().endswith(".pdf")


def _truncate_description(text: str, limit: int = _MAX_DESCRIPTION_LEN) -> str:
    """Trim *text* to ``limit`` characters without breaking words."""
    if not text:
        return ""
    if len(text) <= limit:
        return text
    cut = text[:limit].rstrip()
    last_space = cut.rfind(" ")
    if last_space > 0 and last_space > limit - 50:
        cut = cut[:last_space]
    return cut + "…"


# ══════════════════════════════════════════════════════════════════════════════
# Optional NotifyUsersUseCase shape  (duck-typed) — PHASE 4 FIX
# ══════════════════════════════════════════════════════════════════════════════


@runtime_checkable
class _NotifierLike(Protocol):
    """Structural shape of the notify-users use case.

    PHASE 4 FIX: Updated to match the real ``NotifyUsersUseCase.execute``
    signature (NotifyUsersInput → Result[NotifyUsersOutput, AppError]).
    """

    async def __call__(self, input_dto: NotifyUsersInput) -> Result[NotifyUsersOutput, AppError]: ...


# ══════════════════════════════════════════════════════════════════════════════
# The Use Case
# ══════════════════════════════════════════════════════════════════════════════


class IndexChannelDocumentUseCase:
    """Autonomous channel-listener brain — v3 (48-category aware).

    Construction
    ────────────
    * ``book_repo``:        repository for inserting books.
    * ``metadata_port``:    metadata fetcher (Google Books).
    * ``category_repo``:    OPTIONAL repository for the category tree.
                            When ``None``, the use case falls back to
                            single-pass keyword classification (no
                            subcategory refinement).  Recommended:
                            inject the production :class:`CategoryRepo`.
    * ``notify_uc``:        optional notify-users use case.

    Statelessness
    ─────────────
    The class is stateless aside from injected ports.  One instance
    safely handles concurrent channel-post events.
    """

    def __init__(
        self,
        *,
        book_repo: BookRepo,
        metadata_port: BookMetadataPort,
        category_repo: CategoryRepo | None = None,
        notify_uc: _NotifierLike | None = None,
        categorizer: CategorizationService | None = None,
    ) -> None:
        """Inject the ports and optional sub-use-cases this indexer depends on."""
        self._book_repo = book_repo
        self._metadata_port = metadata_port
        self._notify_uc = notify_uc
        # Phase B/last: use the SHARED two-pass classifier (same instance the
        # harvester uses). Prefer the injected one; otherwise build it from
        # category_repo so this use case keeps working before bootstrap passes it.
        self._categorizer = categorizer or CategorizationService(category_repo=category_repo)

        if category_repo is None and categorizer is None:
            logger.warning(
                "[IndexChannel] No CategoryRepo/categorizer injected — subcategory "
                "refinement DISABLED; falling back to 10-root classification.",
            )

    # ══════════════════════════════════════════════════════════════════════
    # execute()
    # ══════════════════════════════════════════════════════════════════════

    async def __call__(
        self,
        input_dto: IndexChannelDocumentInput,
    ) -> Result[IndexChannelDocumentOutput, AppError]:
        """Run the full indexing pipeline for one channel document."""
        filename = input_dto.filename
        logger.info("[IndexChannel] received: %r", filename)

        # ── Step 1: filter PDFs ───────────────────────────────────────────
        if not _is_pdf(filename):
            logger.debug("[IndexChannel] skipping non-PDF: %r", filename)
            return Err(AppError.INVALID_ARGUMENT)

        # ── Step 2: parse filename ────────────────────────────────────────
        parsed = _parse_filename(filename)
        if not parsed.raw_query:
            logger.info("[IndexChannel] empty query after cleaning: %r", filename)
            return Err(AppError.INVALID_ARGUMENT)

        # ── Step 3: resolve metadata via Language Bridge ─────────────────
        metadata = await self._resolve_metadata(parsed)
        logger.info(
            "[IndexChannel] metadata: title=%r author=%r is_english=%s",
            metadata.title[:60],
            metadata.author[:40],
            parsed.is_english,
        )

        # ── Step 4: build description (with Smart Warning) ───────────────
        description = self._build_description(metadata.description, parsed.is_english)

        # ── Step 5: 🆕 build classification corpus (aggressive cleaning) ─
        corpus = extract_book_signal(
            filename=parsed.raw_query,  # already light-cleaned
            title=metadata.title,
            description=metadata.description,
        )
        logger.debug("[IndexChannel] classification corpus=%r", corpus[:200])

        # ── Step 6: 🆕 two-pass categorisation (shared service) ──────────
        classification = await self._categorizer.classify(
            corpus=corpus,
            fallback_category_id=input_dto.fallback_category_id,
        )
        self._log_classification(classification)

        # ── Step 7: persist via BookRepo.add() ────────────────────────────
        insert_result = await self._persist_new_book(
            metadata=metadata,
            description=description,
            input_dto=input_dto,
            category_id=classification.category_id,
        )

        if insert_result.is_err():
            err = insert_result.unwrap_err()
            if err == AppError.CONFLICT:
                logger.info(
                    "[IndexChannel] duplicate (same title+author already indexed) — skipping insert: title=%r",
                    metadata.title[:60],
                )
                return Err(AppError.CONFLICT)
            logger.warning(
                "[IndexChannel] BookRepo.add failed (%s) for filename=%r",
                err.name,
                filename,
            )
            return Err(err)

        book_id = insert_result.unwrap()
        logger.info(
            "[IndexChannel] ✓ indexed new book id=%d title=%r category=%d via=%s",
            int(book_id),
            metadata.title[:60],
            classification.category_id,
            classification.matched_via,
        )

        # ── Step 8: fire notifications (background — non-blocking) ────────
        if self._notify_uc is not None:
            self._trigger_notifications(book_id)

        detected_lang = metadata.language or ("en" if parsed.is_english else "ar")

        return Ok(
            IndexChannelDocumentOutput(
                book_id=book_id,
                was_new=True,
                detected_language=detected_lang,
                parsed_title=parsed.raw_query,
                final_title=parsed.final_title,
                auto_category_id=classification.category_id,
                category_confident=classification.confident,
                matched_via=classification.matched_via,
                matched_pattern=classification.matched_pattern,
                is_subcategory=classification.is_subcategory,
            )
        )

    # ══════════════════════════════════════════════════════════════════════
    # Metadata resolution (Language Bridge)
    # ══════════════════════════════════════════════════════════════════════

    async def _resolve_metadata(
        self,
        parsed: _ParsedFilename,
    ) -> BookMetadata:
        """Run the Language Bridge: prefer Arabic, fall back to query language."""
        prefer_lang = "ar" if not parsed.is_english else "en"
        result = await self._metadata_port.get_metadata(
            parsed.raw_query,
            prefer_language=prefer_lang,
        )

        if result.is_ok():
            return result.unwrap()

        logger.info(
            "[IndexChannel] metadata lookup failed (%s) — using filename-derived stub",
            result.unwrap_err().name,
        )
        return BookMetadata(
            title=parsed.final_title,
            author="غير معروف",
            description="تمت أرشفته آلياً من قناة التغذية.",
            language="en" if parsed.is_english else "ar",
        )

    @staticmethod
    def _build_description(
        base_description: str,
        is_english_file: bool,
    ) -> str:
        """Trim and prepend the Smart Warning when applicable."""
        truncated = _truncate_description(
            base_description or "تمت أرشفته آلياً من قناة التغذية.",
        )
        if is_english_file:
            return _ENGLISH_FILE_WARNING + truncated
        return truncated

    # ══════════════════════════════════════════════════════════════════════
    # 🆕 Two-pass categorisation — delegated to the shared CategorizationService
    # ══════════════════════════════════════════════════════════════════════
    # (The ladder previously lived here as ``_classify_two_pass`` + helpers;
    #  it now lives in ``application.services.categorization_service`` so the
    #  harvester and this listener classify identically. See ``self._categorizer``.)

    @staticmethod
    def _log_classification(outcome: ClassificationOutcome) -> None:
        """Emit a level-appropriate log line for the chosen category."""
        if outcome.matched_via == "subcategory":
            logger.info(
                "[IndexChannel] ✓ subcategory match: id=%d (confident=%s) tokens=%r",
                outcome.category_id,
                outcome.confident,
                outcome.matched_pattern,
            )
        elif outcome.matched_via == "main":
            level = logger.info if outcome.confident else logger.warning
            level(
                "[IndexChannel] ~ main category only: id=%d (confident=%s) pattern=%r",
                outcome.category_id,
                outcome.confident,
                outcome.matched_pattern,
            )
        elif outcome.matched_via == "full_tree":
            logger.info(
                "[IndexChannel] ~ full-tree match: id=%d (confident=%s) tokens=%r",
                outcome.category_id,
                outcome.confident,
                outcome.matched_pattern,
            )
        else:  # "fallback"
            logger.warning(
                "[IndexChannel] ⚠ fallback bucket: id=%d (admin should review)",
                outcome.category_id,
            )

    # ══════════════════════════════════════════════════════════════════════
    # Persistence
    # ══════════════════════════════════════════════════════════════════════

    async def _persist_new_book(
        self,
        *,
        metadata: BookMetadata,
        description: str,
        input_dto: IndexChannelDocumentInput,
        category_id: int,
    ) -> Result[BookId, AppError]:
        """Construct a :class:`Book` entity and write it via :class:`BookRepo`.

        Storage contract (BAYAN MIGRATION)
        ───────────────────────────────────
        Preferred reference is the universal ``file_url`` (Cloudflare R2) when
        the intake path provides one.  The Telegram channel listener supplies
        ``file_id`` / ``file_unique_id`` instead — the bytes live on Telegram's
        servers — which remain valid as the transitional download handle until
        rows are backfilled to R2.
        """
        book_hash = generate_book_hash(metadata.title, metadata.author)
        file_size_mb = round(input_dto.file_size_bytes / 1_000_000, 6) if input_dto.file_size_bytes > 0 else 0.0

        new_book = Book(
            tenant_id=TenantContext.get() or DEFAULT_TENANT_ID,
            id=BookId(0),  # DB allocates
            title=metadata.title,
            author=metadata.author,
            description=description,
            tags="",
            pub_year=None,
            category_id=category_id,  # 🆕 two-pass result
            file_url=input_dto.file_url or None,  # ← universal R2 URL (when provided)
            file_id=input_dto.file_id,  # ← legacy Telegram reference
            file_unique_id=input_dto.file_unique_id,  # ←
            file_size_mb=file_size_mb,
            book_hash=book_hash,
            work_key=None,
            source_url=None,
            views=0,
            downloads=0,
            added_at=utc_now(),
        )
        return await self._book_repo.add(new_book)

    # ══════════════════════════════════════════════════════════════════════
    # Notifications  — PHASE 4 FIX
    # ══════════════════════════════════════════════════════════════════════

    def _trigger_notifications(self, book_id: BookId) -> None:
        """Schedule :class:`NotifyUsersUseCase` as a fire-and-forget task."""
        if self._notify_uc is None:
            return

        async def _runner() -> None:
            try:
                if self._notify_uc is None:
                    return
                # PHASE 4 FIX: use NotifyUsersInput DTO (matches real signature)
                input_dto = NotifyUsersInput(book_id=book_id)
                result = await self._notify_uc(input_dto)
                if result.is_err():
                    logger.warning(
                        "[IndexChannel] notify_uc returned Err(%s) for book_id=%d",
                        result.unwrap_err().name,
                        int(book_id),
                    )
                else:
                    output = result.unwrap()
                    # BAYAN MIGRATION: notify now RESOLVES delivery intents
                    # (pending_count) rather than delivering inline.
                    logger.info(
                        "[IndexChannel] resolved %d notification intent(s) for book_id=%d",
                        output.pending_count,
                        int(book_id),
                    )
            except Exception as exc:
                logger.error(
                    "[IndexChannel] notify task crashed for book_id=%d: %s",
                    int(book_id),
                    exc,
                    exc_info=True,
                )

        task = asyncio.create_task(
            _runner(),
            name=f"index_channel_notify_book_{int(book_id)}",
        )
        _BACKGROUND_TASKS.add(task)
        task.add_done_callback(_BACKGROUND_TASKS.discard)


# Module-level set keeps strong references to background tasks.
_BACKGROUND_TASKS: set[asyncio.Task[None]] = set()
