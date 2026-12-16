"""infrastructure/bootstrap_features.py.

Feature use cases, scrapers, LLM, and remaining DI wiring.
Extracted from bootstrap.py to reduce the 1870-line monolith.

This covers:
- Scraper adapters (5-adapter facade)
- LLM gateway (primary + fallback)
- Core use cases (search, chat, request, upload, notify)
- Categorization service
- Bulk ingestion
- Channel listener
- Daily discovery
- Notification dispatcher
- Harvest
- Admin use cases
- Profile use cases
- Library use cases
- Reader use cases
- Reviews
- Notifications
- Discover feed
- Chat over HTTP
- Gamification
- Compliance
- API key management
- External port registrations
- Redis Stream setup
"""

from __future__ import annotations

import logging
from typing import Any

from redis.asyncio import Redis

from config.branding import APP_SLUG
from config.settings import get_settings
from infrastructure.env_helpers import optional_env as _optional_env
from infrastructure.env_helpers import require_env as _require_env
from shared.constants import DEFAULT_TENANT_ID

logger = logging.getLogger(__name__)


def _enforce_production_mock_billing_guard(
    *,
    environment: str,
    mock_billing_enabled: bool,
) -> None:
    """Fail the boot if mock billing is enabled in a production environment.

    A production deployment that runs mock billing silently processes payments
    with fake adapter — never acceptable for real revenue.  When ``environment``
    is ``production`` (case-insensitive) and ``mock_billing_enabled`` is true,
    this raises ``RuntimeError`` with an actionable message so an operator who
    forgets to disable mock billing is stopped at boot rather than in staging.

    Parameters
    ----------
    environment:
        The ``ENVIRONMENT`` setting (e.g. ``"production"`` / ``"development"``).
    mock_billing_enabled:
        The ``BillingSettings.mock_billing_enabled`` flag.

    Raises
    ------
    RuntimeError
        If production + mock billing are both active.
    """
    if environment.lower() == "production" and mock_billing_enabled:
        raise RuntimeError(
            "Mock billing is enabled but ENVIRONMENT is 'production'. "
            "Mock billing is DEV-ONLY and must be explicitly disabled for a "
            "production deployment — set BILLING_MOCK_BILLING_ENABLED=false "
            "(or unset it) so the real payment provider (Stripe) is wired "
            "instead. Refusing to boot with fake billing in production."
        )


class FeatureResult:
    """Container for all feature-related instances created during setup."""

    def __init__(self) -> None:
        self.scraper: Any = None
        self.llm_gateway: Any = None
        self.cache: Any = None
        self.billing_port: Any = None
        self.tenant_repo: Any = None
        self.author_repo: Any = None
        self.file_storage: Any = None
        self.notify_adapter: Any = None
        self.discovery_adapter: Any = None
        self.metadata_adapter: Any = None
        self.notification_dispatcher: Any = None
        self.categorization_service: Any = None
        self.search_adapter: Any = None
        self.queue_adapter: Any = None
        self.rate_limiter: Any = None
        # Core use cases
        self.search_uc: Any = None
        self.chat_uc: Any = None
        self.translate_uc: Any = None
        self.request_uc: Any = None
        self.cancel_request_uc: Any = None
        self.upload_uc: Any = None
        self.notify_uc: Any = None
        self.generate_upload_urls_uc: Any = None
        self.create_ingestion_jobs_uc: Any = None
        self.process_ingestion_jobs_uc: Any = None
        self.process_archive_job_uc: Any = None
        self.index_channel_uc: Any = None
        self.daily_discovery_uc: Any = None
        self.harvest_uc: Any = None
        # Admin
        self.get_stats_uc: Any = None
        self.manage_categories_uc: Any = None
        self.manage_users_uc: Any = None
        self.manage_books_uc: Any = None
        self.admin_user_mgmt_uc: Any = None
        # Monitoring (B-7)
        self.monitoring_rules_repo: Any = None
        self.monitoring_metric_reader: Any = None
        self.monitoring_evaluator_uc: Any = None
        # Profile
        self.get_profile_uc: Any = None
        self.update_profile_uc: Any = None
        self.get_user_stats_uc: Any = None
        self.get_user_activity_uc: Any = None
        self.upload_avatar_uc: Any = None
        self.get_login_history_uc: Any = None
        self.get_preferences_uc: Any = None
        self.update_preferences_uc: Any = None
        # Library
        self.library_repo: Any = None
        self.get_saved_books_uc: Any = None
        self.save_book_uc: Any = None
        self.unsave_book_uc: Any = None
        self.list_collections_uc: Any = None
        self.create_collection_uc: Any = None
        self.update_collection_uc: Any = None
        self.delete_collection_uc: Any = None
        self.add_book_to_collection_uc: Any = None
        self.remove_book_from_collection_uc: Any = None
        self.get_recently_viewed_uc: Any = None
        self.record_recently_viewed_uc: Any = None
        # Reader
        self.reader_repo: Any = None
        self.get_bookmarks_uc: Any = None
        self.add_bookmark_uc: Any = None
        self.delete_bookmark_uc: Any = None
        self.get_notes_uc: Any = None
        self.add_note_uc: Any = None
        self.update_note_uc: Any = None
        self.delete_note_uc: Any = None
        self.get_note_anchor_uc: Any = None
        self.upsert_note_anchor_uc: Any = None
        self.delete_note_anchor_uc: Any = None
        self.get_book_content_uc: Any = None
        self.get_reading_progress_uc: Any = None
        self.upsert_reading_progress_uc: Any = None
        # Entitled downloads (P1-3)
        self.download_token_service: Any = None
        self.download_limit_enforcer: Any = None
        self.issue_download_token_uc: Any = None
        # Offline reading download + sync protocol (F4)
        self.offline_repo: Any = None
        self.download_offline_uc: Any = None
        self.list_downloads_uc: Any = None
        self.remove_download_uc: Any = None
        self.mark_opened_uc: Any = None
        # Reviews
        self.review_repo: Any = None
        self.create_review_uc: Any = None
        self.get_book_reviews_uc: Any = None
        self.get_user_reviews_uc: Any = None
        self.mark_helpful_uc: Any = None
        self.delete_review_uc: Any = None
        # Notifications
        self.notification_repo: Any = None
        self.list_notifications_uc: Any = None
        self.mark_read_uc: Any = None
        self.mark_all_read_uc: Any = None
        self.delete_notification_uc: Any = None
        self.get_notif_prefs_uc: Any = None
        self.update_notif_prefs_uc: Any = None
        # Web Push notifications (F5)
        self.push_subscription_repo: Any = None
        self.push_sender: Any = None
        self.subscribe_push_uc: Any = None
        self.unsubscribe_push_uc: Any = None
        # Discover
        self.discover_uc: Any = None
        # Authors (F3)
        self.list_authors_uc: Any = None
        self.get_author_uc: Any = None
        # Categories (C3)
        self.list_categories_uc: Any = None
        # Recommendations (F5)
        self.recommend_engine: Any = None
        self.recommend_uc: Any = None
        # Chat over HTTP
        self.chat_repo_adapter: Any = None
        self.conversation_repo_adapter: Any = None
        self.chat_send_uc: Any = None
        self.chat_stream_uc: Any = None
        self.chat_history_uc: Any = None
        self.chat_delete_uc: Any = None
        self.chat_delete_message_uc: Any = None
        self.create_conv_uc: Any = None
        self.list_conv_uc: Any = None
        self.rename_conv_uc: Any = None
        self.toggle_pin_conv_uc: Any = None
        self.archive_conv_uc: Any = None
        self.delete_conv_uc: Any = None
        self.edit_chat_msg_uc: Any = None
        self.regenerate_chat_uc: Any = None
        self.upload_chat_image_uc: Any = None
        self.react_to_message_uc: Any = None
        self.remove_reaction_uc: Any = None
        # Gamification
        self.gamification_repo: Any = None
        self.gamification_state_uc: Any = None
        self.daily_checkin_uc: Any = None
        self.list_checkins_uc: Any = None
        # Compliance
        self.content_report_repo: Any = None
        self.self_pub_repo: Any = None
        self.report_content_uc: Any = None
        self.report_review_uc: Any = None
        self.list_reports_uc: Any = None
        self.resolve_report_uc: Any = None
        self.submit_book_uc: Any = None
        self.list_pending_uc: Any = None
        self.review_submission_uc: Any = None
        self.list_my_submissions_uc: Any = None
        self.list_my_reports_uc: Any = None
        # API keys
        self.api_key_repo: Any = None
        self.create_api_key_uc: Any = None
        self.list_api_keys_uc: Any = None
        self.revoke_api_key_uc: Any = None
        self.authenticate_api_key_uc: Any = None
        # Billing
        self.select_tier_uc: Any = None
        self.current_plan_uc: Any = None
        self.list_tiers_uc: Any = None
        self.create_checkout_uc: Any = None
        self.handle_webhook_uc: Any = None
        self.billing_history_uc: Any = None
        self.billing_event_repo: Any = None
        # Vocabulary / SRS (Stage 2.1)
        self.vocabulary_repo: Any = None
        self.create_word_uc: Any = None
        self.list_words_uc: Any = None
        self.get_word_uc: Any = None
        self.update_word_uc: Any = None
        self.delete_word_uc: Any = None
        self.get_vocab_stats_uc: Any = None
        self.get_due_words_uc: Any = None
        self.submit_review_uc: Any = None
        self.import_words_uc: Any = None
        # Ingestion job repo
        self.ingestion_job_repo: Any = None
        # Repositories for DI registration
        self.book_repo: Any = None
        self.user_repo: Any = None
        self.admin_repo: Any = None
        self.audit_repo: Any = None
        self.daily_queue_repo: Any = None
        self.request_repo: Any = None
        self.category_repo: Any = None
        self.quota_port: Any = None


async def setup_features(
    bot: Any,
    redis_client: Redis,
    auth_session_factory: Any,
    repos: Any,
    http_session: Any,
    auth_result: Any,
    core_cache: Any = None,
    file_storage: Any = None,
) -> FeatureResult:
    """Wire all feature use cases and external adapters.

    Parameters
    ----------
    bot:
        The bot instance (DepsBot or FakeBot).
    redis_client:
        Shared Redis client.
    auth_session_factory:
        SQLAlchemy async session factory.
    repos:
        ReposResult with all repository instances.
    http_session:
        Shared aiohttp.ClientSession.
    auth_result:
        AuthResult from setup_auth() — used for dependent use cases.

    Returns
    -------
    FeatureResult
        All feature-related instances for registration.

    """
    _di = bot._di_container
    settings = get_settings()
    result = FeatureResult()

    # ── Scraper Adapters (Book Import subsystem) ───────────────────────
    logger.info("[Bootstrap] Wiring infrastructure adapters …")

    from application.ports.external.telegram_port import TelegramPort
    from application.use_cases.decorators import (
        set_cache_port as _set_cache_port,
    )
    from application.use_cases.decorators import (
        set_tenant_cache_ttl as _set_tenant_cache_ttl,
    )
    from infrastructure.adapters.telegram_notify_adapter import TelegramNotifyAdapter

    if settings.BOOK_IMPORT_ENABLED:
        try:
            from application.ports.external.scraper_port import ScraperPort
            from infrastructure.adapters.annas_archive_adapter import AnnasArchiveAdapter
            from infrastructure.adapters.archive_org_adapter import ArchiveOrgAdapter
            from infrastructure.adapters.arxiv_adapter import ArxivAdapter
            from infrastructure.adapters.foulabook_adapter import FoulaBookAdapter
            from infrastructure.adapters.libgen_adapter import LibgenAdapter
            from infrastructure.adapters.scraper_adapter import ScraperAdapter

            archive_adapter = ArchiveOrgAdapter() if _optional_env("SCRAPER_DISABLE_ARCHIVE", "0") != "1" else None
            libgen_adapter = LibgenAdapter() if _optional_env("SCRAPER_DISABLE_LIBGEN", "0") != "1" else None
            annas_adapter = AnnasArchiveAdapter() if _optional_env("SCRAPER_DISABLE_ANNAS", "0") != "1" else None
            foula_adapter = FoulaBookAdapter() if _optional_env("SCRAPER_DISABLE_FOULABOOK", "0") != "1" else None
            arxiv_adapter = ArxivAdapter() if _optional_env("SCRAPER_DISABLE_ARXIV", "0") != "1" else None

            result.scraper = ScraperAdapter(
                archive_adapter=archive_adapter,
                libgen_adapter=libgen_adapter,
                annas_adapter=annas_adapter,
                foula_adapter=foula_adapter,
                arxiv_adapter=arxiv_adapter,
            )

            _active_sources = [
                name
                for name, adp in (
                    ("archive_org", archive_adapter),
                    ("libgen", libgen_adapter),
                    ("annas_archive", annas_adapter),
                    ("foulabook", foula_adapter),
                    ("arxiv", arxiv_adapter),
                )
                if adp is not None
            ]
            if not _active_sources:
                logger.warning(
                    "[Bootstrap] BOOK_IMPORT_ENABLED=true but all scraper sources are disabled; book import has no active sources."
                )
            else:
                logger.info(
                    "[Bootstrap] ScraperAdapter wired with %d source(s): %s",
                    len(_active_sources),
                    ", ".join(_active_sources),
                )
        except Exception as exc:
            # Fault isolation: broken/missing optional import deps must not kill core.
            result.scraper = None
            logger.error(
                "[Bootstrap] Book import adapter wiring failed; core will continue without import: %s",
                exc,
                exc_info=True,
            )
    else:
        result.scraper = None
        logger.info("[Bootstrap] Book import disabled (BOOK_IMPORT_ENABLED=false) — scraper adapters not loaded.")

    # ── Object Storage ──────────────────────────────────────────────────
    from application.ports.external.file_storage_port import FileStoragePort

    if file_storage is not None:
        result.file_storage = file_storage
        logger.info("[Bootstrap] Object storage: using core-provided instance.")
    else:
        from infrastructure.adapters.local_storage_adapter import LocalStorageAdapter
        from infrastructure.adapters.r2_storage_adapter import R2StorageAdapter

        if settings.STORAGE_BACKEND == "r2":
            result.file_storage = R2StorageAdapter.from_settings(settings)
            logger.info(
                "[Bootstrap] Object storage: Cloudflare R2 (bucket=%s).",
                settings.R2_BUCKET,
            )
        else:
            storage_path = _optional_env("STORAGE_PATH", "./data/storage")
            result.file_storage = LocalStorageAdapter(base_path=storage_path)
            logger.info("[Bootstrap] Object storage: local filesystem (%s).", storage_path)

    # ── Notify adapter (Telegram-only, no-op for FakeBot) ───────────────
    from aiogram import Bot as _AiogramBot

    if isinstance(bot, _AiogramBot):
        result.notify_adapter = TelegramNotifyAdapter(bot=bot)
    else:
        result.notify_adapter = None

    # ── LLM Gateway ────────────────────────────────────────────────────
    from application.ports.external.llm_port import LLMPort
    from infrastructure.adapters.gemini_adapter import GeminiAdapter
    from infrastructure.adapters.groq_adapter import GroqAdapter
    from infrastructure.adapters.llm_gateway import LlmGateway
    from infrastructure.adapters.unavailable_llm_adapter import UnavailableLlmAdapter

    groq_api_key = _optional_env("GROQ_API_KEY", "") or settings.GROQ_API_KEY
    gemini_key = _optional_env("GEMINI_API_KEY", "") or settings.GEMINI_API_KEY

    primary_llm: LLMPort | None = None
    fallback_llm: LLMPort | None = None

    primary_adapter: Any = None
    fallback_adapter: Any = None

    if groq_api_key:
        try:
            primary_adapter = GroqAdapter(
                api_key=groq_api_key,
                chat_model=settings.LLM_PRIMARY_MODEL,
                temperature=0.7,
                max_tokens=1024,
                timeout_seconds=15.0,
            )
            logger.info("[Bootstrap] GroqAdapter ready as PRIMARY LLM (model=%s).", settings.LLM_PRIMARY_MODEL)
        except Exception as e:
            logger.warning("[Bootstrap] GroqAdapter init failed: %s", e, exc_info=True)

    if gemini_key:
        try:
            fallback_adapter = GeminiAdapter(
                api_key=gemini_key,
                chat_model=settings.GEMINI_FALLBACK_MODEL,
                intent_model=settings.GEMINI_FALLBACK_MODEL,
                temperature=0.7,
                max_output_tokens=1024,
                timeout_seconds=20.0,
            )
            logger.info("[Bootstrap] GeminiAdapter ready as FALLBACK LLM (model=%s).", settings.GEMINI_FALLBACK_MODEL)
        except Exception as e:
            logger.warning("[Bootstrap] GeminiAdapter init failed: %s", e, exc_info=True)

    if primary_adapter is None and fallback_adapter is None:
        # No key available — graceful degradation unless B_AI_REQUIRED=true
        if settings.B_AI_REQUIRED:
            raise RuntimeError(
                "No LLM adapter available and B_AI_REQUIRED=true. "
                "Set GROQ_API_KEY or GEMINI_API_KEY to enable AI features, "
                "or set B_AI_REQUIRED=false to allow graceful degradation."
            )
        stub = UnavailableLlmAdapter()
        primary_llm = stub
        fallback_llm = None
    elif primary_adapter is None:
        primary_llm = fallback_adapter
        fallback_llm = None
    else:
        primary_llm = primary_adapter
        fallback_llm = fallback_adapter

    result.llm_gateway = LlmGateway(primary=primary_llm, fallback=fallback_llm)

    # ── Cache ───────────────────────────────────────────────────────────
    from application.ports.external.cache_port import CachePort

    if core_cache is not None:
        result.cache = core_cache
    else:
        from infrastructure.adapters.redis_cache_adapter import RedisCacheAdapter

        redis_url = _require_env("REDIS_URL")
        result.cache = RedisCacheAdapter(redis_url=redis_url, key_prefix=APP_SLUG)
        _set_cache_port(result.cache)
        _set_tenant_cache_ttl(60)

    # ── Repositories (from repos argument) ──────────────────────────────
    result.book_repo = repos.book_repo
    result.user_repo = repos.auth_user_repo
    result.admin_repo = repos.admin_repo
    result.audit_repo = repos.audit_repo
    result.daily_queue_repo = repos.daily_queue_repo
    result.request_repo = repos.request_repo
    result.category_repo = repos.category_repo
    result.tenant_repo = repos.tenant_repo
    result.author_repo = repos.author_repo

    # ── Billing ─────────────────────────────────────────────────────────
    from application.ports.external.billing_port import BillingPort
    from application.ports.repositories.billing_event_repo import BillingEventRepo
    from application.use_cases.billing.create_checkout_uc import CreateCheckoutUseCase
    from application.use_cases.billing.get_billing_history_uc import GetBillingHistoryUseCase
    from application.use_cases.billing.get_current_plan_uc import GetCurrentPlanUseCase
    from application.use_cases.billing.handle_webhook_uc import HandleWebhookUseCase
    from application.use_cases.billing.list_available_tiers_uc import ListAvailableTiersUseCase
    from application.use_cases.billing.select_tier_uc import SelectTierUseCase
    from config.billing_settings import BillingSettings, StripeBillingSettings
    from infrastructure.adapters.mock_billing_adapter import MockBillingAdapter
    from infrastructure.adapters.sqlalchemy_billing_event_repo import SqlalchemyBillingEventRepo
    from infrastructure.adapters.stripe_billing_adapter import StripeBillingAdapter

    billing_settings = BillingSettings()
    billing_event_repo = SqlalchemyBillingEventRepo(session_factory=auth_session_factory)
    _enforce_production_mock_billing_guard(
        environment=settings.ENVIRONMENT,
        mock_billing_enabled=billing_settings.mock_billing_enabled,
    )
    if billing_settings.mock_billing_enabled:
        result.billing_port = MockBillingAdapter(tenant_repo=result.tenant_repo)
    else:
        result.billing_port = StripeBillingAdapter(
            tenant_repo=result.tenant_repo,
            settings=StripeBillingSettings(),
        )
    result.billing_event_repo = billing_event_repo
    result.select_tier_uc = SelectTierUseCase(billing_port=result.billing_port)
    result.current_plan_uc = GetCurrentPlanUseCase(billing_port=result.billing_port)
    result.list_tiers_uc = ListAvailableTiersUseCase(billing_port=result.billing_port)
    result.create_checkout_uc = CreateCheckoutUseCase(billing_port=result.billing_port)
    result.handle_webhook_uc = HandleWebhookUseCase(billing_port=result.billing_port, event_repo=billing_event_repo)
    result.billing_history_uc = GetBillingHistoryUseCase(event_repo=billing_event_repo)

    # ── Quota ───────────────────────────────────────────────────────────
    from application.ports.external.quota_port import QuotaPort

    result.quota_port = auth_result.quota_port

    # ── Search (Elasticsearch) ──────────────────────────────────────────
    from application.ports.external.search_port import SearchPort
    from infrastructure.search.elasticsearch_adapter import ElasticsearchAdapter

    es_hosts = settings.ELASTICSEARCH_HOSTS
    if es_hosts:
        result.search_adapter = ElasticsearchAdapter(
            hosts=list(es_hosts) if isinstance(es_hosts, (list, tuple)) else [es_hosts],
            index_name=settings.ELASTICSEARCH_INDEX,
        )
        logger.info(
            "[Bootstrap] SearchPort wired (Elasticsearch: %s).",
            settings.ELASTICSEARCH_INDEX,
        )
    else:
        result.search_adapter = None
        logger.info("[Bootstrap] SearchPort: Elasticsearch not configured — using PostgreSQL FTS.")

    # ── Queue ───────────────────────────────────────────────────────────
    from application.ports.external.queue_port import QueuePort
    from infrastructure.adapters.redis_queue_adapter import RedisQueueAdapter

    result.queue_adapter = RedisQueueAdapter(
        redis=redis_client,
        stream_key=settings.QUEUE_HARVEST_STREAM_KEY,
    )
    logger.info(
        "[Bootstrap] QueuePort wired (Redis stream: %s).",
        settings.QUEUE_HARVEST_STREAM_KEY,
    )

    # ── Rate Limiter ────────────────────────────────────────────────────
    from application.ports.external.rate_limiter_port import RateLimiterPort
    from infrastructure.adapters.redis_rate_limiter import RedisRateLimiter

    result.rate_limiter = RedisRateLimiter(
        redis=redis_client,
        tenant_repo=result.tenant_repo,
    )
    logger.info("[Bootstrap] RateLimiterPort wired (Redis).")

    # ── Core Use Cases ──────────────────────────────────────────────────
    logger.info("[Bootstrap] Wiring use cases …")

    from application.use_cases.cancel_request_use_case import CancelRequestUseCase
    from application.use_cases.chat_use_case import ChatUseCase
    from application.use_cases.notify_user_use_case import NotifyUsersUseCase
    from application.use_cases.request_book_use_case import RequestBookUseCase
    from application.use_cases.search_books_use_case import SearchBooksUseCase
    from application.use_cases.upload_book_use_case import UploadBookUseCase

    result.search_uc = SearchBooksUseCase(
        book_repo=result.book_repo,
        cache=result.cache,
        quota_port=result.quota_port,
        tenant_repo=result.tenant_repo,
        search_port=result.search_adapter,
    )
    result.chat_uc = ChatUseCase(llm=result.llm_gateway, book_repo=result.book_repo, cache=result.cache)

    # ── F6.4: Translation ─────────────────────────────────────────────────
    from application.use_cases.translation.translate_text_uc import TranslateTextUseCase

    result.translate_uc = TranslateTextUseCase(llm=result.llm_gateway)
    result.request_uc = RequestBookUseCase(
        request_repo=result.request_repo,
        daily_queue_repo=result.daily_queue_repo,
        quota_port=result.quota_port,
        tenant_repo=result.tenant_repo,
    )
    result.cancel_request_uc = CancelRequestUseCase(request_repo=result.request_repo)
    result.upload_uc = UploadBookUseCase(
        book_repo=result.book_repo,
        file_storage=result.file_storage,
        quota_port=result.quota_port,
        tenant_repo=result.tenant_repo,
        search_port=result.search_adapter,
    )
    result.notify_uc = NotifyUsersUseCase(request_repo=result.request_repo, book_repo=result.book_repo)

    # ── Categorization Service ──────────────────────────────────────────
    from application.services.categorization_service import CategorizationService

    result.categorization_service = CategorizationService(category_repo=result.category_repo)
    _di.register_instance(CategorizationService, result.categorization_service)

    # ── Bulk Ingestion ──────────────────────────────────────────────────
    from application.ports.repositories.ingestion_job_repo import IngestionJobRepo
    from application.use_cases.create_ingestion_jobs_use_case import CreateIngestionJobsUseCase
    from application.use_cases.generate_upload_urls_use_case import GenerateUploadUrlsUseCase
    from application.use_cases.process_archive_job_use_case import ProcessArchiveJobUseCase
    from application.use_cases.process_ingestion_jobs_use_case import ProcessIngestionJobsUseCase
    from infrastructure.adapters.sqlalchemy_ingestion_job_repo import SqlalchemyIngestionJobRepo

    result.generate_upload_urls_uc = GenerateUploadUrlsUseCase(file_storage=result.file_storage)
    result.ingestion_job_repo = SqlalchemyIngestionJobRepo(session_factory=auth_session_factory)
    result.create_ingestion_jobs_uc = CreateIngestionJobsUseCase(
        file_storage=result.file_storage,
        ingestion_job_repo=result.ingestion_job_repo,
    )
    result.process_ingestion_jobs_uc = ProcessIngestionJobsUseCase(
        ingestion_job_repo=result.ingestion_job_repo,
        book_repo=result.book_repo,
        categorization_service=result.categorization_service,
        file_storage=result.file_storage,
    )
    result.process_archive_job_uc = ProcessArchiveJobUseCase(
        ingestion_job_repo=result.ingestion_job_repo,
        file_storage=result.file_storage,
    )

    # ── Channel Listener ────────────────────────────────────────────────
    from application.use_cases.index_channel_document_use_case import IndexChannelDocumentUseCase
    from infrastructure.adapters.google_books_metadata_adapter import GoogleBooksMetadataAdapter

    google_books_api_key = _optional_env("GOOGLE_BOOKS_API_KEY", "")
    result.metadata_adapter = GoogleBooksMetadataAdapter(
        api_key=google_books_api_key or None,
        timeout_seconds=8.0,
    )
    result.index_channel_uc = IndexChannelDocumentUseCase(
        book_repo=result.book_repo,
        metadata_port=result.metadata_adapter,
        category_repo=result.category_repo,
        notify_uc=result.notify_uc,
    )
    logger.info(
        "[Bootstrap] Channel Listener wired (Google Books key=%s, 48-category two-pass ENABLED)",
        "OK" if google_books_api_key else "anonymous",
    )

    # ── Daily Discovery (Book Import subsystem) ─────────────────────────
    if settings.BOOK_IMPORT_ENABLED:
        from application.use_cases.run_daily_discovery_use_case import RunDailyDiscoveryUseCase
        from infrastructure.adapters.openlibrary_discovery_adapter import OpenLibraryDiscoveryAdapter

        result.discovery_adapter = OpenLibraryDiscoveryAdapter(
            timeout_seconds=30.0,
            rate_limit_retries=3,
            inter_call_delay_seconds=2.0,
        )

        result.daily_discovery_uc = RunDailyDiscoveryUseCase(
            tenant_id=DEFAULT_TENANT_ID,
            discovery=result.discovery_adapter,
            book_repo=result.book_repo,
            queue_repo=result.daily_queue_repo,
            cache=result.cache,
            queue_maxsize=200,
            api_concurrency=2,
            page_size=50,
            min_score=4.0,
        )
        logger.info("[Bootstrap] Daily Discovery use case wired (OpenLibrary).")
    else:
        result.discovery_adapter = None
        result.daily_discovery_uc = None
        logger.info("[Bootstrap] Book import disabled — daily discovery not wired.")

    # ── Notification Dispatcher ─────────────────────────────────────────
    from infrastructure.adapters.redis_stream_dispatcher import RedisStreamNotificationDispatcher
    from infrastructure.adapters.sqlalchemy_notification_repo import SqlalchemyNotificationRepo

    result.notification_repo = SqlalchemyNotificationRepo(session_factory=auth_session_factory)

    result.notification_dispatcher = RedisStreamNotificationDispatcher(
        redis=redis_client,
        session_factory=auth_session_factory,
        notification_repo=result.notification_repo,
    )

    # ── Harvest (Book Import subsystem) ─────────────────────────────────
    if settings.BOOK_IMPORT_ENABLED and result.scraper is not None:
        from application.use_cases.harvest_book_use_case import HarvestBookUseCase

        result.harvest_uc = HarvestBookUseCase(
            tenant_id=DEFAULT_TENANT_ID,
            book_repo=result.book_repo,
            request_repo=result.request_repo,
            queue_repo=result.daily_queue_repo,
            audit_repo=result.audit_repo,
            scraper=result.scraper,
            file_storage=result.file_storage,
            upload_use_case=result.upload_uc,
            notify_use_case=result.notify_uc,
            notification_dispatcher=result.notification_dispatcher,
            categorizer=result.categorization_service,
        )
        logger.info("[Bootstrap] HarvestBookUseCase wired.")
    else:
        result.harvest_uc = None
        logger.info("[Bootstrap] Book import disabled or scraper unavailable — harvest not wired.")

    # ── Admin Use Cases ─────────────────────────────────────────────────
    from application.admin.manage_admin_users_use_case import AdminUserManagementUseCase
    from application.admin.manage_books_use_case import ManageBooksUseCase
    from application.admin.manage_categories_use_case import ManageCategoriesUseCase
    from application.admin.manage_users_use_case import ManageUsersUseCase

    result.manage_categories_uc = ManageCategoriesUseCase(
        category_repo=result.category_repo,
        audit_repo=result.audit_repo,
    )
    result.manage_books_uc = ManageBooksUseCase(
        book_repo=result.book_repo,
        audit_repo=result.audit_repo,
        search_port=result.search_adapter,
    )

    # ── Monitoring (B-7) ────────────────────────────────────────────────
    if redis_client is not None:
        from application.ports.external.monitoring_metric_port import MonitoringMetricPort
        from application.ports.repositories.monitoring_rule_repo import MonitoringRuleRepo
        from application.use_cases.monitoring.evaluate_monitoring_rules_use_case import (
            EvaluateMonitoringRulesUseCase,
        )
        from infrastructure.adapters.redis_monitoring_metric_reader import (
            RedisMonitoringMetricReader,
        )
        from infrastructure.adapters.redis_monitoring_rule_repo import RedisMonitoringRuleRepo

        result.monitoring_rules_repo = RedisMonitoringRuleRepo(redis=redis_client)
        result.monitoring_metric_reader = RedisMonitoringMetricReader(redis=redis_client)
        result.monitoring_evaluator_uc = EvaluateMonitoringRulesUseCase(
            rules_repo=result.monitoring_rules_repo,
            metric_reader=result.monitoring_metric_reader,
        )
        _di.register_instance(MonitoringRuleRepo, result.monitoring_rules_repo)
        _di.register_instance(MonitoringMetricPort, result.monitoring_metric_reader)
        _di.register_instance(EvaluateMonitoringRulesUseCase, result.monitoring_evaluator_uc)
        logger.info("[Bootstrap] Monitoring rule evaluator wired (B-7).")
    result.manage_users_uc = ManageUsersUseCase(
        user_repo=result.user_repo,
        admin_repo=result.admin_repo,
        audit_repo=result.audit_repo,
    )
    result.admin_user_mgmt_uc = AdminUserManagementUseCase(
        user_repo=repos.auth_user_repo,
        role_repo=repos.auth_role_repo,
        audit_repo=result.audit_repo,
    )

    # ── Profile Use Cases ───────────────────────────────────────────────
    from application.use_cases.profile.get_login_history_use_case import GetLoginHistoryUseCase
    from application.use_cases.profile.get_preferences_use_case import GetPreferencesUseCase
    from application.use_cases.profile.get_profile_use_case import GetProfileUseCase
    from application.use_cases.profile.get_user_activity_use_case import GetUserActivityUseCase
    from application.use_cases.profile.get_user_stats_use_case import GetUserStatsUseCase
    from application.use_cases.profile.update_preferences_use_case import UpdatePreferencesUseCase
    from application.use_cases.profile.update_profile_use_case import UpdateProfileUseCase
    from application.use_cases.profile.upload_avatar_use_case import UploadAvatarUseCase

    result.get_profile_uc = GetProfileUseCase(
        user_repo=repos.auth_user_repo,
        current_plan_uc=result.current_plan_uc,
    )
    result.update_profile_uc = UpdateProfileUseCase(user_repo=repos.auth_user_repo)
    result.get_user_stats_uc = GetUserStatsUseCase(
        user_repo=repos.auth_user_repo,
        book_request_repo=result.request_repo,
        library_repo=repos.library_repo,
    )
    result.get_user_activity_uc = GetUserActivityUseCase(audit_repo=result.audit_repo)
    result.upload_avatar_uc = UploadAvatarUseCase(
        user_repo=repos.auth_user_repo,
        file_storage=result.file_storage,
    )
    result.get_login_history_uc = GetLoginHistoryUseCase(
        login_event_repo=repos.auth_login_event_repo,
    )
    result.get_preferences_uc = GetPreferencesUseCase(user_repo=repos.auth_user_repo)
    result.update_preferences_uc = UpdatePreferencesUseCase(user_repo=repos.auth_user_repo)

    # ── Library Use Cases ───────────────────────────────────────────────
    from application.ports.repositories.library_repo import LibraryRepo
    from application.use_cases.library.add_book_to_collection_use_case import AddBookToCollectionUseCase
    from application.use_cases.library.create_collection_use_case import CreateCollectionUseCase
    from application.use_cases.library.delete_collection_use_case import DeleteCollectionUseCase
    from application.use_cases.library.get_recently_viewed_use_case import GetRecentlyViewedUseCase
    from application.use_cases.library.get_saved_books_use_case import GetSavedBooksUseCase
    from application.use_cases.library.list_collections_use_case import ListCollectionsUseCase
    from application.use_cases.library.record_recently_viewed_use_case import RecordRecentlyViewedUseCase
    from application.use_cases.library.remove_book_from_collection_use_case import RemoveBookFromCollectionUseCase
    from application.use_cases.library.save_book_use_case import SaveBookUseCase
    from application.use_cases.library.unsave_book_use_case import UnsaveBookUseCase
    from application.use_cases.library.update_collection_use_case import UpdateCollectionUseCase

    result.library_repo = repos.library_repo
    result.get_saved_books_uc = None  # built once reader/offline repos exist (below)
    result.save_book_uc = SaveBookUseCase(library_repo=result.library_repo)
    result.unsave_book_uc = UnsaveBookUseCase(library_repo=result.library_repo)
    result.list_collections_uc = ListCollectionsUseCase(library_repo=result.library_repo)
    result.create_collection_uc = CreateCollectionUseCase(library_repo=result.library_repo)
    result.update_collection_uc = UpdateCollectionUseCase(library_repo=result.library_repo)
    result.delete_collection_uc = DeleteCollectionUseCase(library_repo=result.library_repo)
    result.add_book_to_collection_uc = AddBookToCollectionUseCase(library_repo=result.library_repo)
    result.remove_book_from_collection_uc = RemoveBookFromCollectionUseCase(library_repo=result.library_repo)
    result.get_recently_viewed_uc = GetRecentlyViewedUseCase(
        library_repo=result.library_repo, book_repo=result.book_repo
    )
    result.record_recently_viewed_uc = RecordRecentlyViewedUseCase(
        library_repo=result.library_repo, book_repo=result.book_repo
    )

    # ── Reader Use Cases ────────────────────────────────────────────────
    from application.ports.repositories.reader_repo import ReaderRepo
    from application.use_cases.reader.add_bookmark_use_case import AddBookmarkUseCase
    from application.use_cases.reader.add_note_use_case import AddNoteUseCase
    from application.use_cases.reader.delete_bookmark_use_case import DeleteBookmarkUseCase
    from application.use_cases.reader.delete_note_anchor_use_case import DeleteNoteAnchorUseCase
    from application.use_cases.reader.delete_note_use_case import DeleteNoteUseCase
    from application.use_cases.reader.get_book_content_use_case import GetBookContentUseCase
    from application.use_cases.reader.get_bookmarks_use_case import GetBookmarksUseCase
    from application.use_cases.reader.get_note_anchor_use_case import GetNoteAnchorUseCase
    from application.use_cases.reader.get_notes_use_case import GetNotesUseCase
    from application.use_cases.reader.get_reading_progress_use_case import GetReadingProgressUseCase
    from application.use_cases.reader.update_note_use_case import UpdateNoteUseCase
    from application.use_cases.reader.upsert_note_anchor_use_case import UpsertNoteAnchorUseCase
    from application.use_cases.reader.upsert_reading_progress_use_case import UpsertReadingProgressUseCase
    from infrastructure.adapters.sqlalchemy_reader_repo import SqlalchemyReaderRepo

    result.reader_repo = SqlalchemyReaderRepo(session_factory=auth_session_factory)
    result.get_bookmarks_uc = GetBookmarksUseCase(reader_repo=result.reader_repo)
    result.add_bookmark_uc = AddBookmarkUseCase(reader_repo=result.reader_repo)
    result.delete_bookmark_uc = DeleteBookmarkUseCase(reader_repo=result.reader_repo)
    result.get_notes_uc = GetNotesUseCase(reader_repo=result.reader_repo)
    result.add_note_uc = AddNoteUseCase(reader_repo=result.reader_repo)
    result.update_note_uc = UpdateNoteUseCase(reader_repo=result.reader_repo)
    result.delete_note_uc = DeleteNoteUseCase(reader_repo=result.reader_repo)
    result.get_note_anchor_uc = GetNoteAnchorUseCase(reader_repo=result.reader_repo)
    result.upsert_note_anchor_uc = UpsertNoteAnchorUseCase(reader_repo=result.reader_repo)
    result.delete_note_anchor_uc = DeleteNoteAnchorUseCase(reader_repo=result.reader_repo)
    result.get_book_content_uc = GetBookContentUseCase(reader_repo=result.reader_repo, book_repo=result.book_repo)
    result.get_reading_progress_uc = GetReadingProgressUseCase(reader_repo=result.reader_repo)
    result.upsert_reading_progress_uc = UpsertReadingProgressUseCase(reader_repo=result.reader_repo)

    # ── Entitled, expiring downloads (P1-3) ──────────────────────────────
    from application.services.download_limit_enforcer import DownloadLimitEnforcer
    from application.services.download_token_service import DownloadTokenService
    from application.use_cases.download.issue_download_token_use_case import IssueDownloadTokenUseCase
    from infrastructure.adapters.redis_download_limit_enforcer import RedisDownloadLimitEnforcer

    _download_token_secret = settings.DOWNLOAD_TOKEN_SECRET or _require_env("JWT_SECRET_KEY")
    result.download_token_service = DownloadTokenService(
        _download_token_secret,
        ttl_seconds=settings.DOWNLOAD_TOKEN_TTL_SECONDS,
        redis_client=redis_client,
    )
    # The download quota is enforced centrally (Redis) so multiple uvicorn
    # workers share one window instead of N per-process counters (audit §10.3).
    if redis_client is not None:
        result.download_limit_enforcer = RedisDownloadLimitEnforcer(
            redis=redis_client,
            max_downloads=settings.DOWNLOAD_LIMIT_PER_WINDOW,
            window_seconds=settings.DOWNLOAD_LIMIT_WINDOW_SECONDS,
        )
    else:
        result.download_limit_enforcer = DownloadLimitEnforcer(
            max_downloads=settings.DOWNLOAD_LIMIT_PER_WINDOW,
            window_seconds=settings.DOWNLOAD_LIMIT_WINDOW_SECONDS,
        )
    result.issue_download_token_uc = IssueDownloadTokenUseCase(
        book_repo=result.book_repo,
        token_service=result.download_token_service,
    )

    # ── Offline reading download + sync protocol (F4) ─────────────────────
    from application.ports.repositories.offline_repo import OfflineRepo
    from application.use_cases.offline.download_book_uc import DownloadBookUseCase
    from application.use_cases.offline.list_downloads_uc import ListDownloadsUseCase
    from application.use_cases.offline.remove_download_uc import RemoveDownloadUseCase
    from application.use_cases.offline.toggle_open_uc import MarkOpenedUseCase
    from infrastructure.adapters.sqlalchemy_offline_repo import SqlalchemyOfflineRepo

    result.offline_repo = SqlalchemyOfflineRepo(session_factory=auth_session_factory)

    result.get_saved_books_uc = GetSavedBooksUseCase(
        library_repo=result.library_repo,
        book_repo=result.book_repo,
        reader_repo=result.reader_repo,
        offline_repo=result.offline_repo,
    )
    result.download_offline_uc = DownloadBookUseCase(
        book_repo=result.book_repo,
        issue_download_token_uc=result.issue_download_token_uc,
        offline_repo=result.offline_repo,
    )
    result.list_downloads_uc = ListDownloadsUseCase(
        offline_repo=result.offline_repo,
        book_repo=result.book_repo,
    )
    result.remove_download_uc = RemoveDownloadUseCase(offline_repo=result.offline_repo)
    result.mark_opened_uc = MarkOpenedUseCase(offline_repo=result.offline_repo)

    # ── Reviews ─────────────────────────────────────────────────────────
    from application.ports.repositories.review_repo import ReviewRepo
    from application.use_cases.reviews.create_review_use_case import CreateReviewUseCase
    from application.use_cases.reviews.delete_review_use_case import DeleteReviewUseCase
    from application.use_cases.reviews.get_book_reviews_use_case import GetBookReviewsUseCase
    from application.use_cases.reviews.get_user_reviews_use_case import GetUserReviewsUseCase
    from application.use_cases.reviews.mark_helpful_use_case import MarkHelpfulUseCase
    from infrastructure.adapters.sqlalchemy_review_repo import SqlalchemyReviewRepo

    result.review_repo = SqlalchemyReviewRepo(session_factory=auth_session_factory)
    result.create_review_uc = CreateReviewUseCase(review_repo=result.review_repo)
    result.get_book_reviews_uc = GetBookReviewsUseCase(review_repo=result.review_repo)
    result.get_user_reviews_uc = GetUserReviewsUseCase(review_repo=result.review_repo)
    result.mark_helpful_uc = MarkHelpfulUseCase(review_repo=result.review_repo)
    result.delete_review_uc = DeleteReviewUseCase(review_repo=result.review_repo)

    # GetSystemStatsUseCase (with review_repo now available)
    from application.admin.get_system_stats_use_case import GetSystemStatsUseCase

    result.get_stats_uc = GetSystemStatsUseCase(
        user_repo=result.user_repo,
        book_repo=result.book_repo,
        admin_repo=result.admin_repo,
        audit_repo=result.audit_repo,
        book_request_repo=result.request_repo,
        review_repo=result.review_repo,
    )

    # ── Notifications ───────────────────────────────────────────────────
    from application.ports.repositories.notification_repo import NotificationRepo
    from application.use_cases.notifications.delete_notification_uc import DeleteNotificationUseCase
    from application.use_cases.notifications.get_preferences_uc import GetNotificationPreferencesUseCase
    from application.use_cases.notifications.list_notifications_uc import ListNotificationsUseCase
    from application.use_cases.notifications.mark_all_notifications_read_uc import MarkAllNotificationsReadUseCase
    from application.use_cases.notifications.mark_notification_read_uc import MarkNotificationReadUseCase
    from application.use_cases.notifications.update_preferences_uc import UpdateNotificationPreferenceUseCase

    result.list_notifications_uc = ListNotificationsUseCase(notification_repo=result.notification_repo)
    result.mark_read_uc = MarkNotificationReadUseCase(notification_repo=result.notification_repo)
    result.mark_all_read_uc = MarkAllNotificationsReadUseCase(notification_repo=result.notification_repo)
    result.delete_notification_uc = DeleteNotificationUseCase(notification_repo=result.notification_repo)
    result.get_notif_prefs_uc = GetNotificationPreferencesUseCase(notification_repo=result.notification_repo)
    result.update_notif_prefs_uc = UpdateNotificationPreferenceUseCase(notification_repo=result.notification_repo)

    # ── Web Push notifications (F5) ─────────────────────────────────────────
    from application.ports.repositories.push_subscription_repo import PushSubscriptionRepo
    from application.use_cases.notifications.push_subscribe_uc import SubscribePushUseCase
    from application.use_cases.notifications.push_unsubscribe_uc import UnsubscribePushUseCase
    from infrastructure.adapters.sqlalchemy_push_subscription_repo import SqlalchemyPushSubscriptionRepo
    from infrastructure.adapters.webpush_adapter import WebPushSender

    result.push_subscription_repo = SqlalchemyPushSubscriptionRepo(session_factory=auth_session_factory)
    result.push_sender = WebPushSender(
        subscription_repo=result.push_subscription_repo,
        vapid_private_key=settings.VAPID_PRIVATE_KEY,
        vapid_public_key=settings.VAPID_PUBLIC_KEY,
        vapid_subject=settings.VAPID_SUBJECT,
    )
    result.subscribe_push_uc = SubscribePushUseCase(subscription_repo=result.push_subscription_repo)
    result.unsubscribe_push_uc = UnsubscribePushUseCase(subscription_repo=result.push_subscription_repo)
    # Attach the sender to the already-built dispatcher so every notification
    # row write also fans out a Web Push (best-effort).
    result.notification_dispatcher._push_sender = result.push_sender

    # ── Discover Feed ───────────────────────────────────────────────────
    from application.use_cases.discover.get_discover_feed_uc import GetDiscoverFeedUseCase

    result.discover_uc = GetDiscoverFeedUseCase(
        book_repo=result.book_repo,
        category_repo=result.category_repo,
        library_repo=result.library_repo,
        cache=result.cache,
    )

    # ── Authors (F3) ─────────────────────────────────────────────────────
    from application.use_cases.authors.get_author_uc import GetAuthorUseCase
    from application.use_cases.authors.list_authors_uc import ListAuthorsUseCase

    result.list_authors_uc = ListAuthorsUseCase(author_repo=result.author_repo)
    result.get_author_uc = GetAuthorUseCase(
        author_repo=result.author_repo,
        book_repo=result.book_repo,
    )

    # ── Categories (C3): tree + counts ────────────────────────────────────
    from application.use_cases.categories.list_categories_uc import ListCategoriesUseCase

    result.list_categories_uc = ListCategoriesUseCase(
        category_repo=result.category_repo,
        book_repo=result.book_repo,
    )

    # ── Recommendations (F5) ──────────────────────────────────────────────
    from application.ports.external.recommendation_port import RecommendationPort
    from application.use_cases.recommendations.recommend_books_uc import RecommendBooksUseCase
    from infrastructure.adapters.book_recommendation_engine import BookRecommendationEngine

    result.recommend_engine = BookRecommendationEngine(
        book_repo=result.book_repo,
        library_repo=result.library_repo,
        reader_repo=result.reader_repo,
    )
    result.recommend_uc = RecommendBooksUseCase(
        recommendation_port=result.recommend_engine,
        category_repo=result.category_repo,
    )

    # ── Chat over HTTP ──────────────────────────────────────────────────
    from application.ports.repositories.chat_repo import ChatRepo
    from application.ports.repositories.conversation_repo import ConversationRepo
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
    from application.use_cases.chat.send_chat_message_uc import SendChatMessageUseCase
    from application.use_cases.chat.toggle_pin_conversation_uc import TogglePinConversationUseCase
    from infrastructure.adapters.sqlalchemy_chat_repo import SqlalchemyChatRepo
    from infrastructure.adapters.sqlalchemy_conversation_repo import SqlalchemyConversationRepo

    result.chat_repo_adapter = SqlalchemyChatRepo(session_factory=auth_session_factory)
    result.conversation_repo_adapter = SqlalchemyConversationRepo(session_factory=auth_session_factory)

    result.chat_send_uc = SendChatMessageUseCase(
        chat_use_case=result.chat_uc,
        chat_repo=result.chat_repo_adapter,
        conversation_repo=result.conversation_repo_adapter,
    )
    result.chat_stream_uc = SendChatMessageStreamUseCase(
        chat_use_case=result.chat_uc,
        chat_repo=result.chat_repo_adapter,
        conversation_repo=result.conversation_repo_adapter,
        llm=result.llm_gateway,
    )
    result.chat_history_uc = GetChatHistoryUseCase(chat_repo=result.chat_repo_adapter)
    result.chat_delete_uc = DeleteChatHistoryUseCase(chat_repo=result.chat_repo_adapter)
    result.chat_delete_message_uc = DeleteChatMessageUseCase(chat_repo=result.chat_repo_adapter)
    result.create_conv_uc = CreateConversationUseCase(conversation_repo=result.conversation_repo_adapter)
    result.list_conv_uc = ListConversationsUseCase(conversation_repo=result.conversation_repo_adapter)
    result.rename_conv_uc = RenameConversationUseCase(conversation_repo=result.conversation_repo_adapter)
    result.toggle_pin_conv_uc = TogglePinConversationUseCase(conversation_repo=result.conversation_repo_adapter)
    result.archive_conv_uc = ArchiveConversationUseCase(conversation_repo=result.conversation_repo_adapter)
    result.delete_conv_uc = DeleteConversationUseCase(
        conversation_repo=result.conversation_repo_adapter,
        chat_repo=result.chat_repo_adapter,
    )
    result.edit_chat_msg_uc = EditChatMessageUseCase(chat_repo=result.chat_repo_adapter)
    result.regenerate_chat_uc = RegenerateChatMessageUseCase(
        chat_use_case=result.chat_uc,
        chat_repo=result.chat_repo_adapter,
        llm=result.llm_gateway,
    )
    from application.use_cases.chat.upload_chat_image_uc import UploadChatImageUseCase

    result.upload_chat_image_uc = UploadChatImageUseCase(file_storage=result.file_storage)
    result.react_to_message_uc = ReactToMessageUseCase(chat_repo=result.chat_repo_adapter)
    result.remove_reaction_uc = RemoveReactionUseCase(chat_repo=result.chat_repo_adapter)

    # ── Gamification ────────────────────────────────────────────────────
    from application.ports.repositories.gamification_repo import GamificationRepo
    from application.use_cases.gamification.daily_checkin_uc import DailyCheckinUseCase
    from application.use_cases.gamification.get_gamification_state_uc import GetGamificationStateUseCase
    from application.use_cases.gamification.list_checkins_uc import ListCheckinsUseCase
    from infrastructure.adapters.sqlalchemy_gamification_repo import SqlalchemyGamificationRepo

    result.gamification_repo = SqlalchemyGamificationRepo(session_factory=auth_session_factory)
    result.gamification_state_uc = GetGamificationStateUseCase(gamification_repo=result.gamification_repo)
    result.daily_checkin_uc = DailyCheckinUseCase(gamification_repo=result.gamification_repo)
    result.list_checkins_uc = ListCheckinsUseCase(gamification_repo=result.gamification_repo)

    # ── Vocabulary / SRS (Stage 2.1) ──────────────────────────────────
    from application.ports.repositories.vocabulary_repo import VocabularyRepo
    from application.use_cases.vocabulary.create_word_uc import CreateWordUseCase
    from application.use_cases.vocabulary.delete_word_uc import DeleteWordUseCase
    from application.use_cases.vocabulary.get_due_words_uc import GetDueWordsUseCase
    from application.use_cases.vocabulary.get_stats_uc import GetStatsUseCase
    from application.use_cases.vocabulary.get_word_uc import GetWordUseCase
    from application.use_cases.vocabulary.import_words_uc import ImportWordsUseCase
    from application.use_cases.vocabulary.list_words_uc import ListWordsUseCase
    from application.use_cases.vocabulary.submit_review_uc import SubmitReviewUseCase
    from application.use_cases.vocabulary.update_word_uc import UpdateWordUseCase
    from infrastructure.adapters.sqlalchemy_vocabulary_repo import SqlalchemyVocabularyRepo

    result.vocabulary_repo = SqlalchemyVocabularyRepo(session_factory=auth_session_factory)
    result.create_word_uc = CreateWordUseCase(vocab_repo=result.vocabulary_repo)
    result.list_words_uc = ListWordsUseCase(vocab_repo=result.vocabulary_repo)
    result.get_word_uc = GetWordUseCase(vocab_repo=result.vocabulary_repo)
    result.update_word_uc = UpdateWordUseCase(vocab_repo=result.vocabulary_repo)
    result.delete_word_uc = DeleteWordUseCase(vocab_repo=result.vocabulary_repo)
    result.get_vocab_stats_uc = GetStatsUseCase(vocab_repo=result.vocabulary_repo)
    result.get_due_words_uc = GetDueWordsUseCase(vocab_repo=result.vocabulary_repo)
    result.submit_review_uc = SubmitReviewUseCase(vocab_repo=result.vocabulary_repo)
    result.import_words_uc = ImportWordsUseCase(vocab_repo=result.vocabulary_repo)

    # ── Compliance (content reports + self-publishing) ──────────────────
    from application.ports.repositories.content_report_repo import ContentReportRepo
    from application.ports.repositories.self_pub_repo import SelfPubRepo
    from application.use_cases.compliance.list_content_reports_uc import ListContentReportsUseCase
    from application.use_cases.compliance.list_my_reports_uc import ListMyReportsUseCase
    from application.use_cases.compliance.list_my_submissions_uc import ListMySubmissionsUseCase
    from application.use_cases.compliance.list_pending_submissions_uc import ListPendingSubmissionsUseCase
    from application.use_cases.compliance.report_content_uc import ReportContentUseCase
    from application.use_cases.compliance.report_review_uc import ReportReviewUseCase
    from application.use_cases.compliance.resolve_content_report_uc import ResolveContentReportUseCase
    from application.use_cases.compliance.review_submission_uc import ReviewSubmissionUseCase
    from application.use_cases.compliance.submit_book_uc import SubmitBookUseCase
    from infrastructure.adapters.sqlalchemy_content_report_repo import SqlalchemyContentReportRepo
    from infrastructure.adapters.sqlalchemy_self_pub_repo import SqlalchemySelfPubRepo

    result.content_report_repo = SqlalchemyContentReportRepo(session_factory=auth_session_factory)
    result.self_pub_repo = SqlalchemySelfPubRepo(session_factory=auth_session_factory)

    result.report_content_uc = ReportContentUseCase(content_report_repo=result.content_report_repo)
    result.report_review_uc = ReportReviewUseCase(
        content_report_repo=result.content_report_repo,
        review_repo=result.review_repo,
    )
    result.list_reports_uc = ListContentReportsUseCase(content_report_repo=result.content_report_repo)
    result.resolve_report_uc = ResolveContentReportUseCase(content_report_repo=result.content_report_repo)
    result.submit_book_uc = SubmitBookUseCase(self_pub_repo=result.self_pub_repo)
    result.list_pending_uc = ListPendingSubmissionsUseCase(self_pub_repo=result.self_pub_repo)
    result.review_submission_uc = ReviewSubmissionUseCase(
        self_pub_repo=result.self_pub_repo, book_repo=result.book_repo
    )
    result.list_my_submissions_uc = ListMySubmissionsUseCase(self_pub_repo=result.self_pub_repo)
    result.list_my_reports_uc = ListMyReportsUseCase(content_report_repo=result.content_report_repo)

    # ── API Key Management ──────────────────────────────────────────────
    from application.ports.repositories.api_key_repo import ApiKeyRepo
    from application.use_cases.api_keys.authenticate_api_key_uc import AuthenticateApiKeyUseCase
    from application.use_cases.api_keys.create_api_key_uc import CreateApiKeyUseCase
    from application.use_cases.api_keys.list_api_keys_uc import ListApiKeysUseCase
    from application.use_cases.api_keys.revoke_api_key_uc import RevokeApiKeyUseCase
    from infrastructure.adapters.sqlalchemy_api_key_repo import SqlalchemyApiKeyRepo

    result.api_key_repo = SqlalchemyApiKeyRepo(session_factory=auth_session_factory)
    result.create_api_key_uc = CreateApiKeyUseCase(api_key_repo=result.api_key_repo, tenant_repo=result.tenant_repo)
    result.list_api_keys_uc = ListApiKeysUseCase(api_key_repo=result.api_key_repo)
    result.revoke_api_key_uc = RevokeApiKeyUseCase(api_key_repo=result.api_key_repo)
    result.authenticate_api_key_uc = AuthenticateApiKeyUseCase(api_key_repo=result.api_key_repo)

    # ════════════════════════════════════════════════════════════════════════
    # DI REGISTRATION — All use cases, repos, and ports
    # ════════════════════════════════════════════════════════════════════════
    logger.info("[Bootstrap] Registering use-cases in punq container …")

    # Core
    _di.register_instance(SearchBooksUseCase, result.search_uc)
    _di.register_instance(ChatUseCase, result.chat_uc)
    _di.register_instance(TranslateTextUseCase, result.translate_uc)
    _di.register_instance(RequestBookUseCase, result.request_uc)
    _di.register_instance(CancelRequestUseCase, result.cancel_request_uc)
    if result.harvest_uc is not None:
        _di.register_instance(HarvestBookUseCase, result.harvest_uc)
    _di.register_instance(UploadBookUseCase, result.upload_uc)
    _di.register_instance(NotifyUsersUseCase, result.notify_uc)
    _di.register_instance(GenerateUploadUrlsUseCase, result.generate_upload_urls_uc)

    # Bulk ingestion
    _di.register_instance(IngestionJobRepo, result.ingestion_job_repo)
    _di.register_instance(CreateIngestionJobsUseCase, result.create_ingestion_jobs_uc)
    _di.register_instance(ProcessIngestionJobsUseCase, result.process_ingestion_jobs_uc)
    _di.register_instance(ProcessArchiveJobUseCase, result.process_archive_job_uc)

    # Channel + Discovery
    _di.register_instance(IndexChannelDocumentUseCase, result.index_channel_uc)
    if result.daily_discovery_uc is not None:
        _di.register_instance(RunDailyDiscoveryUseCase, result.daily_discovery_uc)

    # Admin
    _di.register_instance(GetSystemStatsUseCase, result.get_stats_uc)
    _di.register_instance(ManageCategoriesUseCase, result.manage_categories_uc)
    _di.register_instance(ManageBooksUseCase, result.manage_books_uc)
    _di.register_instance(ManageUsersUseCase, result.manage_users_uc)
    _di.register_instance(AdminUserManagementUseCase, result.admin_user_mgmt_uc)

    # Billing
    _di.register_instance(SelectTierUseCase, result.select_tier_uc)
    _di.register_instance(GetCurrentPlanUseCase, result.current_plan_uc)
    _di.register_instance(ListAvailableTiersUseCase, result.list_tiers_uc)
    _di.register_instance(CreateCheckoutUseCase, result.create_checkout_uc)
    _di.register_instance(HandleWebhookUseCase, result.handle_webhook_uc)
    _di.register_instance(GetBillingHistoryUseCase, result.billing_history_uc)
    _di.register_instance(BillingEventRepo, result.billing_event_repo)

    # Profile
    _di.register_instance(GetProfileUseCase, result.get_profile_uc)
    _di.register_instance(UpdateProfileUseCase, result.update_profile_uc)
    _di.register_instance(GetUserStatsUseCase, result.get_user_stats_uc)
    _di.register_instance(GetUserActivityUseCase, result.get_user_activity_uc)
    _di.register_instance(UploadAvatarUseCase, result.upload_avatar_uc)
    _di.register_instance(GetLoginHistoryUseCase, result.get_login_history_uc)
    _di.register_instance(GetPreferencesUseCase, result.get_preferences_uc)
    _di.register_instance(UpdatePreferencesUseCase, result.update_preferences_uc)

    # API Keys
    _di.register_instance(ApiKeyRepo, result.api_key_repo)
    _di.register_instance(CreateApiKeyUseCase, result.create_api_key_uc)
    _di.register_instance(ListApiKeysUseCase, result.list_api_keys_uc)
    _di.register_instance(RevokeApiKeyUseCase, result.revoke_api_key_uc)
    _di.register_instance(AuthenticateApiKeyUseCase, result.authenticate_api_key_uc)

    # Library
    _di.register_instance(LibraryRepo, result.library_repo)
    _di.register_instance(GetSavedBooksUseCase, result.get_saved_books_uc)
    _di.register_instance(SaveBookUseCase, result.save_book_uc)
    _di.register_instance(UnsaveBookUseCase, result.unsave_book_uc)
    _di.register_instance(ListCollectionsUseCase, result.list_collections_uc)
    _di.register_instance(CreateCollectionUseCase, result.create_collection_uc)
    _di.register_instance(UpdateCollectionUseCase, result.update_collection_uc)
    _di.register_instance(DeleteCollectionUseCase, result.delete_collection_uc)
    _di.register_instance(AddBookToCollectionUseCase, result.add_book_to_collection_uc)
    _di.register_instance(RemoveBookFromCollectionUseCase, result.remove_book_from_collection_uc)
    _di.register_instance(GetRecentlyViewedUseCase, result.get_recently_viewed_uc)
    _di.register_instance(RecordRecentlyViewedUseCase, result.record_recently_viewed_uc)

    # Reader
    _di.register_instance(ReaderRepo, result.reader_repo)
    _di.register_instance(GetBookmarksUseCase, result.get_bookmarks_uc)
    _di.register_instance(AddBookmarkUseCase, result.add_bookmark_uc)
    _di.register_instance(DeleteBookmarkUseCase, result.delete_bookmark_uc)
    _di.register_instance(GetNotesUseCase, result.get_notes_uc)
    _di.register_instance(AddNoteUseCase, result.add_note_uc)
    _di.register_instance(UpdateNoteUseCase, result.update_note_uc)
    _di.register_instance(DeleteNoteUseCase, result.delete_note_uc)
    _di.register_instance(GetNoteAnchorUseCase, result.get_note_anchor_uc)
    _di.register_instance(UpsertNoteAnchorUseCase, result.upsert_note_anchor_uc)
    _di.register_instance(DeleteNoteAnchorUseCase, result.delete_note_anchor_uc)
    _di.register_instance(GetBookContentUseCase, result.get_book_content_uc)
    _di.register_instance(GetReadingProgressUseCase, result.get_reading_progress_uc)
    _di.register_instance(UpsertReadingProgressUseCase, result.upsert_reading_progress_uc)

    # Entitled downloads (P1-3)
    _di.register_instance(DownloadTokenService, result.download_token_service)
    _di.register_instance(DownloadLimitEnforcer, result.download_limit_enforcer)
    _di.register_instance(IssueDownloadTokenUseCase, result.issue_download_token_uc)

    # Offline reading download + sync protocol (F4)
    _di.register_instance(OfflineRepo, result.offline_repo)
    _di.register_instance(DownloadBookUseCase, result.download_offline_uc)
    _di.register_instance(ListDownloadsUseCase, result.list_downloads_uc)
    _di.register_instance(RemoveDownloadUseCase, result.remove_download_uc)
    _di.register_instance(MarkOpenedUseCase, result.mark_opened_uc)

    # Reviews
    _di.register_instance(ReviewRepo, result.review_repo)
    _di.register_instance(CreateReviewUseCase, result.create_review_uc)
    _di.register_instance(GetBookReviewsUseCase, result.get_book_reviews_uc)
    _di.register_instance(GetUserReviewsUseCase, result.get_user_reviews_uc)
    _di.register_instance(MarkHelpfulUseCase, result.mark_helpful_uc)
    _di.register_instance(DeleteReviewUseCase, result.delete_review_uc)

    # Notifications
    _di.register_instance(NotificationRepo, result.notification_repo)
    _di.register_instance(ListNotificationsUseCase, result.list_notifications_uc)
    _di.register_instance(MarkNotificationReadUseCase, result.mark_read_uc)
    _di.register_instance(MarkAllNotificationsReadUseCase, result.mark_all_read_uc)
    _di.register_instance(DeleteNotificationUseCase, result.delete_notification_uc)
    _di.register_instance(GetNotificationPreferencesUseCase, result.get_notif_prefs_uc)
    _di.register_instance(UpdateNotificationPreferenceUseCase, result.update_notif_prefs_uc)

    # Web Push notifications (F5)
    from application.use_cases.notifications.push_subscribe_uc import SubscribePushUseCase
    from application.use_cases.notifications.push_unsubscribe_uc import UnsubscribePushUseCase

    _di.register_instance(PushSubscriptionRepo, result.push_subscription_repo)
    _di.register_instance(SubscribePushUseCase, result.subscribe_push_uc)
    _di.register_instance(UnsubscribePushUseCase, result.unsubscribe_push_uc)

    # Discover
    _di.register_instance(GetDiscoverFeedUseCase, result.discover_uc)

    # Authors (F3)
    from application.ports.repositories.author_repo import AuthorRepo

    _di.register_instance(AuthorRepo, result.author_repo)
    _di.register_instance(GetAuthorUseCase, result.get_author_uc)
    _di.register_instance(ListAuthorsUseCase, result.list_authors_uc)

    # Categories (C3)
    from application.use_cases.categories.list_categories_uc import ListCategoriesUseCase

    _di.register_instance(ListCategoriesUseCase, result.list_categories_uc)

    # Recommendations (F5)
    from application.use_cases.recommendations.recommend_books_uc import RecommendBooksUseCase

    _di.register_instance(RecommendationPort, result.recommend_engine)
    _di.register_instance(RecommendBooksUseCase, result.recommend_uc)

    # Chat over HTTP
    _di.register_instance(ChatRepo, result.chat_repo_adapter)
    _di.register_instance(ConversationRepo, result.conversation_repo_adapter)
    _di.register_instance(SendChatMessageUseCase, result.chat_send_uc)
    _di.register_instance(SendChatMessageStreamUseCase, result.chat_stream_uc)
    _di.register_instance(GetChatHistoryUseCase, result.chat_history_uc)
    _di.register_instance(DeleteChatHistoryUseCase, result.chat_delete_uc)
    _di.register_instance(DeleteChatMessageUseCase, result.chat_delete_message_uc)
    _di.register_instance(CreateConversationUseCase, result.create_conv_uc)
    _di.register_instance(ListConversationsUseCase, result.list_conv_uc)
    _di.register_instance(RenameConversationUseCase, result.rename_conv_uc)
    _di.register_instance(TogglePinConversationUseCase, result.toggle_pin_conv_uc)
    _di.register_instance(ArchiveConversationUseCase, result.archive_conv_uc)
    _di.register_instance(DeleteConversationUseCase, result.delete_conv_uc)
    _di.register_instance(EditChatMessageUseCase, result.edit_chat_msg_uc)
    _di.register_instance(RegenerateChatMessageUseCase, result.regenerate_chat_uc)
    _di.register_instance(UploadChatImageUseCase, result.upload_chat_image_uc)
    _di.register_instance(ReactToMessageUseCase, result.react_to_message_uc)
    _di.register_instance(RemoveReactionUseCase, result.remove_reaction_uc)

    # Gamification
    _di.register_instance(GamificationRepo, result.gamification_repo)
    _di.register_instance(GetGamificationStateUseCase, result.gamification_state_uc)
    _di.register_instance(DailyCheckinUseCase, result.daily_checkin_uc)
    _di.register_instance(ListCheckinsUseCase, result.list_checkins_uc)

    # Vocabulary / SRS (Stage 2.1)
    from application.use_cases.vocabulary.create_word_uc import CreateWordUseCase as _CreateWordUseCase
    from application.use_cases.vocabulary.delete_word_uc import DeleteWordUseCase as _DeleteWordUseCase
    from application.use_cases.vocabulary.get_due_words_uc import GetDueWordsUseCase as _GetDueWordsUseCase
    from application.use_cases.vocabulary.get_stats_uc import GetStatsUseCase as _GetStatsUseCase
    from application.use_cases.vocabulary.get_word_uc import GetWordUseCase as _GetWordUseCase
    from application.use_cases.vocabulary.import_words_uc import ImportWordsUseCase as _ImportWordsUseCase
    from application.use_cases.vocabulary.list_words_uc import ListWordsUseCase as _ListWordsUseCase
    from application.use_cases.vocabulary.submit_review_uc import SubmitReviewUseCase as _SubmitReviewUseCase
    from application.use_cases.vocabulary.update_word_uc import UpdateWordUseCase as _UpdateWordUseCase

    _di.register_instance(VocabularyRepo, result.vocabulary_repo)
    _di.register_instance(_CreateWordUseCase, result.create_word_uc)
    _di.register_instance(_ListWordsUseCase, result.list_words_uc)
    _di.register_instance(_GetWordUseCase, result.get_word_uc)
    _di.register_instance(_UpdateWordUseCase, result.update_word_uc)
    _di.register_instance(_DeleteWordUseCase, result.delete_word_uc)
    _di.register_instance(_GetStatsUseCase, result.get_vocab_stats_uc)
    _di.register_instance(_GetDueWordsUseCase, result.get_due_words_uc)
    _di.register_instance(_SubmitReviewUseCase, result.submit_review_uc)
    _di.register_instance(_ImportWordsUseCase, result.import_words_uc)

    # Compliance
    _di.register_instance(ContentReportRepo, result.content_report_repo)
    _di.register_instance(SelfPubRepo, result.self_pub_repo)
    _di.register_instance(ReportContentUseCase, result.report_content_uc)
    _di.register_instance(ReportReviewUseCase, result.report_review_uc)
    _di.register_instance(ListContentReportsUseCase, result.list_reports_uc)
    _di.register_instance(ResolveContentReportUseCase, result.resolve_report_uc)
    _di.register_instance(SubmitBookUseCase, result.submit_book_uc)
    _di.register_instance(ListPendingSubmissionsUseCase, result.list_pending_uc)
    _di.register_instance(ReviewSubmissionUseCase, result.review_submission_uc)
    _di.register_instance(ListMySubmissionsUseCase, result.list_my_submissions_uc)
    _di.register_instance(ListMyReportsUseCase, result.list_my_reports_uc)

    # Repositories for DI
    from application.ports.repositories.admin_repo import AdminRepo
    from application.ports.repositories.audit_repo import AuditRepo
    from application.ports.repositories.book_repo import BookRepo
    from application.ports.repositories.book_request_repo import BookRequestRepo
    from application.ports.repositories.category_repo import CategoryRepo
    from application.ports.repositories.daily_queue_repo import DailyQueueRepo
    from application.ports.repositories.tenant_repo import TenantRepo
    from application.ports.repositories.user_repo import UserRepo

    _di.register_instance(BookRepo, result.book_repo)
    _di.register_instance(UserRepo, repos.auth_user_repo)
    _di.register_instance(AdminRepo, result.admin_repo)
    _di.register_instance(DailyQueueRepo, result.daily_queue_repo)
    _di.register_instance(CategoryRepo, result.category_repo)
    _di.register_instance(TenantRepo, result.tenant_repo)
    _di.register_instance(BookRequestRepo, result.request_repo)
    _di.register_instance(AuditRepo, result.audit_repo)
    _di.register_instance(LibraryRepo, result.library_repo)

    # External ports
    from application.ports.external.discovery_port import DiscoveryPort

    _di.register_instance(CachePort, result.cache)
    _di.register_instance(ScraperPort, result.scraper)
    _di.register_instance(FileStoragePort, result.file_storage)
    _di.register_instance(DiscoveryPort, result.discovery_adapter)
    _di.register_instance(BillingPort, result.billing_port)
    _di.register_instance(QuotaPort, result.quota_port)

    if result.search_adapter is not None:
        from application.ports.external.search_port import SearchPort

        _di.register_instance(SearchPort, result.search_adapter)

    if result.queue_adapter is not None:
        from application.ports.external.queue_port import QueuePort

        _di.register_instance(QueuePort, result.queue_adapter)

    if result.rate_limiter is not None:
        from application.ports.external.rate_limiter_port import RateLimiterPort

        _di.register_instance(RateLimiterPort, result.rate_limiter)

    if result.notification_dispatcher is not None:
        from application.ports.external.notification_dispatch_port import NotificationDispatchPort

        _di.register_instance(NotificationDispatchPort, result.notification_dispatcher)

    # Telegram delivery port (presentation only — not for FakeBot)
    if result.notify_adapter is not None:
        _di.register_instance(TelegramPort, result.notify_adapter)

    # ── Redis Stream consumer groups ─────────────────────────────────────
    from infrastructure.consumers.redis_stream_setup import ensure_streams_and_groups

    try:
        await ensure_streams_and_groups(redis_client)
    except Exception as exc:
        logger.warning("[Bootstrap] Redis Stream setup failed (non-fatal): %s", exc)

    return result
