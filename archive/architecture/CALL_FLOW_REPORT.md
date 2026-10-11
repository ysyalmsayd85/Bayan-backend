# CALL_FLOW_REPORT.md

**Project:** Bayan backend
**Method:** Call chains traced from source (`calls` edges in `.graphify/graph.json` — 1,675 directed calls — cross-validated against endpoint handlers and use-case bodies). Entry points are the HTTP routers, Telegram handlers, and worker loops.
**Confidence legend:** `EXTRACTED` = every step traced in source. `INFERRED` = intermediate steps derived from ports/patterns without line-by-line confirmation.

The system has three entry surfaces that share the same use-case layer:
1. **HTTP API** (`presentation/api/routers/*` → `presentation/api/deps_*.py` → `application/use_cases/*`)
2. **Telegram bot** (`presentation/telegram/handlers/*` → `application/use_cases/*`)
3. **Background worker** (`entrypoints/worker_main.py` → `infrastructure/jobs/*`)

DI is resolved through a container built in `infrastructure/bootstrap*.py`; routers obtain use cases via `presentation/api/dependencies.py` (`get_container`, `resolve_dep`, `get_*_use_case`).

---

## 1. Authentication (email + password login)

**`POST /api/v1/auth/login`** → `login_password()` — `presentation/api/routers/auth_router.py:266`

1. `check_auth_rate_limit(request, "login")` — `presentation/api/auth_rate_limiter.py:97` (in-memory sliding window; `_MemoryStore`)
2. `Depends(get_login_with_password_use_case)` — `presentation/api/dependencies.py` → container resolves `LoginWithPasswordUseCase` from `infrastructure/bootstrap_features.py` (wired with `UserRepo`, `Argon2Hasher`, `IssueSessionUseCase`, `LoginEventRepo`, `TotpRepo`, `JwtPort`)
3. `LoginWithPasswordUseCase.__call__(LoginWithPasswordInput)` — `application/use_cases/auth/login_with_password_use_case.py:62`
   1. `user_repo.get_by_email(email)` — `SqlalchemyUserRepo` (`infrastructure/adapters/sqlalchemy_user_account_repo.py` or `sqlalchemy_user_repo.py`)
   2. If user missing / unverified / no hash → `_log_failed_event()` → `Err(AppError.UNAUTHENTICATED | VERIFICATION_REQUIRED)`
   3. `hasher.verify(password_hash, password)` — `Argon2Hasher` (`infrastructure/adapters/argon2_hasher.py`)
   4. **2FA branch:** `totp_repo.get_by_user_id()` → if `totp.enabled` → `jwt_port.sign_challenge_token(user.id)` → returns `requires_2fa=True` challenge
   5. `IssueSessionUseCase.__call__(IssueSessionInput)` — `application/use_cases/auth/issue_session_use_case.py`
      - generates `access_token` (JWT via `JwtPort.sign_access_token`) and `refresh_token`
      - persists `UserSession` via `session_repo.create()` — `SqlalchemySessionRepo`
   6. `_log_success_event()` → `login_event_repo.create(LoginEvent)` — `SqlalchemyLoginEventRepo`
4. Router sets `bayan_session` + `bayan_refresh` **httpOnly Secure SameSite=lax cookies** — `_set_auth_cookies()` `auth_router.py:123`
5. Returns `TokenOut { access_token, refresh_token, user_id, expires_in, tenant_id, is_new_user }`

**Refresh:** `POST /auth/refresh` → `refresh_session_use_case.py` → verifies refresh token against `SessionRepo` (rotation; reuse detection increments `AUTH_REFRESH_REUSE_DETECTED_TOTAL`, `auth_router.py:220`).

**Logout:** `POST /auth/logout` → `logout_use_case.py` → revokes session + blacklists access token via `RedisTokenStoreAdapter`.

*Confidence: `EXTRACTED`.*

---

## 2. Registration

**`POST /api/v1/auth/register`** → `register()` — `auth_router.py:305` (returns 201)

1. `check_auth_rate_limit(request, "register")`
2. `RegisterUserUseCase.__call__(RegisterUserInput)` — `application/use_cases/auth/register_user_uc.py:58`
   1. Validate email + password ≥ 8 chars → `Err(INVALID_INPUT)` otherwise
   2. `user_repo.get_by_email(email)` → `Err(EMAIL_ALREADY_EXISTS)` if exists
   3. `mk_user_id()`, `mk_tenant_id()`, `_slugify(tenant_name)`
   4. `tenant_repo.save(Tenant(tier=FREE))` — retry loop on slug `CONFLICT` (`_slugify`, suffix `-2..-99`)
   5. `hasher.hash(password)` → `Argon2Hasher`
   6. `user_repo.save(User(status=UNVERIFIED))`
   7. `_generate_code()` → `secrets.randbelow(900000)+100000`
   8. `token_store.setex("verify:{email}:{code}", ttl=10min)` — `RedisTokenStoreAdapter` (`infrastructure/adapters/redis_token_store_adapter.py`)
   9. `email_port.send_verification_code(...)` — `infrastructure/adapters/email_adapter.py`
3. Returns `RegisterOut { user_id, tenant_id, message }`

**Verify:** `POST /auth/verify-email` → `ConfirmEmailUseCase` → reads token store → sets `email_verified=True` → `user_repo.update()`.
**Resend:** `POST /auth/resend-verification` → `SendVerificationEmailUseCase`.

*Confidence: `EXTRACTED`.*

---

## 3. Google Login

**`POST /api/v1/auth/google`** → `login_google()` — `auth_router.py:179`

1. `Depends(get_login_with_google_use_case)` (may be `None` if OAuth not configured → `AppError.UNAVAILABLE`)
2. `LoginWithGoogleUseCase.__call__(LoginWithGoogleInput(id_token))` — `application/use_cases/auth/login_with_google_use_case.py:106`
   1. `google_oauth.verify_id_token(id_token)` — `GoogleOAuthAdapter` (`infrastructure/adapters/google_oauth_adapter.py`): decodes JWT header, fetches Google public keys, validates `sub`/audience/expiry; raises `TokenInvalidError` on failure
   2. On failure → `_log_failed_event()` → `Err(TOKEN_INVALID)`
   3. `ResolveIdentityUseCase.__call__(ResolveIdentityInput(provider="google", provider_identity=google_sub, email, email_verified))` — `application/use_cases/auth/resolve_identity_use_case.py` → `identity_repo.resolve()` → returns `UserId` + `is_new_user` (creates `UserIdentity` + `User` if new)
   4. If verified email → `on_verified(email, user_id)` hook (seeds email+password, merges legacy account)
   5. `IssueSessionUseCase.__call__(IssueSessionInput)` → tokens + `UserSession` persisted
   6. `_log_success_event()` → `login_event_repo.create()`
3. `_set_auth_cookies(response, access, refresh)` → `TokenOut`

*Confidence: `EXTRACTED`.*

---

## 4. Book Upload

Two paths: **admin bulk upload** and **self-publishing**.

### 4a. Admin bulk upload (presigned URLs + ingestion jobs)
1. `POST /api/v1/admin/books/upload-urls` → `GenerateUploadUrlsUseCase` — `application/use_cases/generate_upload_urls_use_case.py`
   - validates file list/count via `BULK_UPLOAD_MAX_FILES` (`config/settings.py:147`)
   - `file_storage.generate_presigned_upload_url(...)` — `R2StorageAdapter` (`infrastructure/adapters/r2_storage_adapter.py`); local mode returns non-presigned path (`LocalStorageAdapter`)
2. Client uploads directly to R2.
3. `POST /api/v1/admin/books/ingest` → `CreateIngestionJobsUseCase` — `application/use_cases/create_ingestion_jobs_use_case.py`
   - `ingestion_job_repo.create()` per URL — `SqlalchemyIngestionJobRepo`
   - dispatch via `RedisStreamNotificationDispatcher.dispatch()` (`infrastructure/adapters/redis_stream_dispatcher.py:40`)
4. Worker polls `book_ingestion_jobs` → `ProcessIngestionJobsUseCase` (`application/use_cases/process_ingestion_jobs_use_case.py`) → downloads from R2 → `ProcessArchiveJobUseCase` (`process_archive_job_use_case.py`) → metadata extraction → `book_repo.add()`.

### 4b. Self-publishing
1. `POST /api/v1/library/upload-url` → `selfpub_router.generate_upload_url` — `compliance_router.py:141`
2. `POST /api/v1/library/submit` → `SubmitBookUseCase` — `application/use_cases/compliance/submit_book_uc.py`
3. `GET /api/v1/library/submissions` / `POST /admin/submissions/{id}/review` → review workflow (`review_submission_uc.py`).

*Confidence: `EXTRACTED` for endpoints + use cases; `INFERRED` for exact worker job-to-use-case dispatch sequence.*

---

## 5. Book Reading

**`GET /api/v1/books/{book_id}`** → `books_router.get_book()` → `BookRepo.get_by_id()` → `Book` domain entity (`domain/entities/book.py`) → `BookOut` schema.

**`GET /api/v1/books/{book_id}/content`** → `reader_router.get_content()` → `GetBookContentUseCase` (`application/use_cases/reader/get_book_content_use_case.py`):
1. `book_repo.get_by_id(book_id)` → guard: missing → `Err(NOT_FOUND)`
2. `reader_repo.get_content(book_id)` — `SqlalchemyReaderRepo` (`infrastructure/adapters/sqlalchemy_reader_repo.py`) reads `book_contents`
3. fallback to `file_storage.download_to_path(...)` / R2 object fetch if DB content absent
4. returns content + `book_contents` metadata.

**Bookmarks/notes:**
- `GET/POST /books/{book_id}/bookmarks` → `ListBookmarks/AddBookmarkUseCase` → `reader_repo.*`
- `GET/POST /books/{book_id}/notes`, `DELETE /books/{book_id}/notes/{note_id}` → `AddNoteUseCase`/`DeleteNoteUseCase` → `reader_repo.*`

**Download:** `GET /books/{book_id}/download` → `GetBookLicenseUseCase`-adjacent `get_download_url` → resolves storage URL for the book file.

*Confidence: `EXTRACTED`.*

---

## 6. Search

**`GET /api/v1/books/search`** → `books_router.search_books()` → `SearchBooksUseCase` — `application/use_cases/search_books_use_case.py`

1. Build `SearchQueryDTO` (normalize via `shared.text_normalize.clean_search_query` / `fold_arabic`)
2. `@enforce_quota` decorator — `application/use_cases/decorators.py` (checks `RedisQuotaEnforcer` / `QuotaPort` by tenant tier)
3. `book_repo.search(...)` — `SqlalchemyBookRepo` (`infrastructure/adapters/sqlalchemy_book_repo.py:657`): ILIKE + Arabic FTS (`search_vector @@ plainto_tsquery('arabic_ext', ...)` — see migration `0036_fts_arabic_ext`), pagination via `shared/pagination.py` `Paginated`/`Page`
4. Optional `cache_port.get/set` round-trip (`CachePort` → `RedisCacheAdapter`)
5. Scored + sorted → `SearchBooksOutput(books=Paginated[Book], from_scraper=False)`
6. **Bot variant:** `presentation/telegram/handlers/search_handler.py` → same `SearchBooksUseCase`; zero-result → offers "harvest" fallback (`search_handler.py`), which routes to `HarvestBookUseCase` external search (`application/use_cases/harvest_book_use_case.py:452`).

*Confidence: `EXTRACTED`.*

---

## 7. Library

**`GET /api/v1/users/me/saved-books`** → `GetSavedBooksUseCase` → `library_repo.list_saved(book_ids)` → `SqlalchemyLibraryRepo` (`infrastructure/adapters/sqlalchemy_library_repo.py`) — via `library_router.py`.

- `POST/DELETE /users/me/saved-books/{book_id}` → `SaveBook/UnsaveBookUseCase`
- `GET/POST /users/me/collections` + nested → `ListCollections`, `CreateCollection`, `UpdateCollection`, `DeleteCollection`, `AddBookToCollection`, `RemoveBookFromCollection` (`application/use_cases/library/*`)
- `GET/POST /users/me/recently-viewed` → `GetRecentlyViewed/RecordRecentlyViewedUseCase` (writes `recently_viewed` via `library_repo`)

All gate on `Depends(get_current_user)` (`presentation/api/auth_deps.py:30` — Bearer JWT → `jwt_port.verify_access_token` → `user_repo.get_by_id`).

*Confidence: `EXTRACTED`.*

---

## 8. AI Chat

**`POST /api/v1/chat/send`** → `chat_router.chat_send()` → `SendChatMessageUseCase` — `application/use_cases/chat/send_chat_message_uc.py`

1. `conversation_repo.create(user_id)` if no `conversation_id` — `SqlalchemyConversationRepo`
2. `chat_repo.add_message(role="user")` — `SqlalchemyChatRepo`
3. `ChatUseCase.execute(ChatInput)` — `application/use_cases/chat_use_case.py`:
   - `search_intent` classification (`domain/services/search_intent.py` → `SearchIntentResult`)
   - routing: **search** intent → `SearchBooksUseCase`; **book** intent → `GetBookContentUseCase`; else **LLM reply** via `LLMGateway`/`LLMPort`
   - LLM backend: `GeminiAdapter` (`infrastructure/adapters/gemini_adapter.py`) with `GroqAdapter` fallback (graph hyperedge `LLM Fallback Chain (Groq → Gemini)` `EXTRACTED 0.90`; also `llm_gateway/`)
   - category guessing via `domain/services/category_matcher.py` when message suggests a book request
4. `chat_repo.add_message(role="assistant")`
5. `chat_repo.enforce_retention(max_messages=100)`
6. Returns `SendChatMessageOutput { reply, route, conversation_id }`

**Conversations:** `GET/POST /chat/conversations`, `PATCH …/rename`, `POST …/pin|archive`, `DELETE …` → `ChatConversationUseCases`; `GET/DELETE /chat/history` → `GetChatHistoryUseCase`/`DeleteChatHistoryUseCase`.

*Confidence: `EXTRACTED`.*

---

## 9. Reviews

**`POST /api/v1/reviews`** → `reviews_router.create_review()` → `CreateReviewUseCase` — `application/use_cases/reviews/create_review_use_case.py`:
1. validate input (`ReviewSubmissionInput`)
2. `book_repo.get_by_id(book_id)` → guard
3. `review_repo.create(Review(...))` — `SqlalchemyReviewRepo`
4. update book rating aggregate (`book_repo.update_rating` — `INFERRED`)
5. optional audit `audit_repo.create()`

**Others:** `GET /books/{id}/reviews` → `GetBookReviewsUseCase`; `GET /reviews` → `GetUserReviewsUseCase`; `POST /reviews/{id}/helpful` → `MarkHelpfulUseCase` (toggles `review_helpful` row); `DELETE /reviews/{id}` → `DeleteReviewUseCase` (owner or admin).

**Report path:** `POST /reviews/{review_id}/report` → `report_review_uc.py` → `content_report_repo.create()` (compliance context).

*Confidence: `EXTRACTED`.*

---

## 10. Admin

Representative flows:

1. **`POST /api/v1/admin/books/ingest`** → `admin_books_router.create_ingestion_jobs()` → `CreateIngestionJobsUseCase` → `ingestion_job_repo.create()` + `RedisStreamNotificationDispatcher.dispatch()` (queue push).
2. **`POST /api/v1/admin/users/{user_id}/toggle-status`** → `AdminUserManagementUseCase` (`application/admin/manage_users_use_case.py`) → `user_account_repo.update_status()` + `audit_repo.create()`; guarded by `get_current_admin` + `require_permission` (`presentation/api/rbac_deps.py`, `presentation/api/admin_rate_limiter.py`).
3. **`POST /api/v1/admin/admin-users/grant`** → `AdminUserManagementUseCase.list/grant/revoke` → `admin_repo.save()`.
4. **`GET /api/v1/admin/stats`** → `GetSystemStatsUseCase` — `application/admin/get_system_stats_use_case.py:371` (150-line `execute`) → aggregates counts from `book_repo`, `user_repo`, `request_repo`, `audit_repo`, `review_repo`, `ingestion_job_repo`.
5. **`GET /api/v1/roles`, `POST /roles/assign`** → `ListRolesUseCase`, `AssignRoleUseCase` → `role_repo`/`identity_resolver_adapter` (ACL bridge, graph Community 4: `IdentityResolverAdapter`).
6. **`POST /api/v1/backup/create`** → `BackupAdapter.create_backup()` (`infrastructure/adapters/backup_adapter.py`) → `pg_dump` subprocess; **`POST /backup/restore/{name}`** → restore.
7. **`POST /api/v1/cache/flush`** → flush cache; **`POST /maintenance/vacuum-db`** → raw `VACUUM` via session (`admin_system_ops.py`).

Admin auth stack (all admin routers): `X-Admin-Key` header (`ADMIN_API_KEY`, `config/settings.py:258`) OR admin JWT (`get_current_admin`) → `check_admin_rate_limit` → `require_permission`.

*Confidence: `EXTRACTED`.*

---

## 11. API Request Lifecycle

**`POST /api/v1/…`** — `entrypoints/api_main.py` (uvicorn) → FastAPI app `presentation/api/app.py:create_app`:

1. **Middleware chain (order):**
   1. `CORSMiddleware` (restricted origins, credentials) — `app.py:116`
   2. `_add_security_headers` — HSTS + nosniff + `X-Frame-Options: DENY` — `app.py:124`
   3. `setup_rate_limiter(app)` — `RateLimiter` (in-memory) — `app.py:140`
   4. `setup_metrics(app)` — Prometheus metrics middleware — `app.py:141`
   5. `setup_observability` + `setup_tracing_middleware` — OpenTelemetry (`shared/tracing.py`) — `app.py:142-143`
   6. `TenantResolverMiddleware` — resolves tenant from header/JWT → `TenantContext.set()` — `app.py:144`
2. **Routing:** `app.include_router(api_router, prefix="/api/v1")` — `routers/__init__.py:87-114`
3. **Dependency injection:** `presentation/api/dependencies.py` `get_container()` → `resolve_dep(container, Port, "Name")` → concrete adapter from `infrastructure/bootstrap*.py`
4. **Auth guard:** `Depends(get_current_user)` — `auth_deps.py:30` (Bearer JWT verify) or `get_current_admin`
5. **Use case execution** → domain entities → repo adapter → SQLAlchemy async session (`infrastructure/database/engine.py` `get_async_session_factory`, pool_size=5/overflow=5)
6. **Error mapping:** `http_error(AppError)` → `presentation/api/dependencies.py` `app_error_to_code()`/`app_error_to_status()` → unified `{"detail": {"detail":…, "code":…}}`; 404 handler normalizes — `app.py:132`
7. **Response:** Pydantic `response_model` schema → JSON.

*Confidence: `EXTRACTED`.*

---

## 12. Background Workers

**`entrypoints/worker_main.py:main()`** — `Worker` process:

1. `init_telemetry` + `sentry_init` + `install_signal_handlers(_shutdown_event)`
2. `setup_dependencies(FakeBot())` → builds DI container (`infrastructure/bootstrap*.py`)
3. Resolves: `HarvestBookUseCase`, `DailyQueueRepo`, `BookRepo`, `ReaderRepo`, `FileStoragePort`, `RunDailyDiscoveryUseCase`, `PurgeExpiredAccountsUseCase`, `RefreshProviderDataUseCase`, `SessionRepo`
4. **`asyncio.gather` of concurrent loops** (`worker_main.py:534`):
   - `_run_worker_loop(harvest_uc, queue_repo, book_repo)` — polls `daily_download_queue` → `_process_one_item` (`worker_main.py:140`) → `harvest_uc.execute()` (book hash dedup → `book_repo.add()`) → `_safe_process`
   - `_listen_for_queue_notifications(dsn)` — Postgres `LISTEN/NOTIFY` → `_on_queue_notification` → wake worker (`worker_main.py:103-130`)
   - `_run_health_server(container)` — aiohttp health endpoint
   - `run_account_purge_loop(purge_uc)` — `infrastructure/jobs/account_purge_job.py` (deletes expired/restore-eligible accounts)
   - `run_provider_refresh_loop(refresh_uc)` — `infrastructure/jobs/provider_refresh_job.py` (OAuth refresh)
   - `run_session_cleanup_loop(session_repo)` — `infrastructure/jobs/session_cleanup_job.py` (expired sessions)
   - `run_content_extraction_loop(book_repo, reader_repo, file_storage)` — `infrastructure/jobs/content_extraction_job.py` (PDF/epub → text extraction into `book_contents`)
   - `_run_backup_loop()` — periodic `pg_dump` (`worker_main.py:336`)
5. All loops honor `_shutdown_event`; `teardown_worker_dependencies` + sentry/telemetry shutdown in `finally`.

**Bot process** (`entrypoints/bot_main.py:main`): `_create_bot()` → `_create_dispatcher()` (aiogram `Dispatcher`) → `_run_polling(dp, bot, shutdown_event)` → dispatches to `presentation/telegram/handlers/*` (search, chat, download, admin, book_action, channel_listener, etc.) which call the same application use cases. Graph community cluster confirms shared handlers (`book_action_handler`, `chat_handler`, `categories_handler`).

**Dead/unwired:** `infrastructure/jobs/repo_comparison_job.py` is never imported (`EXTRACTED` — zero fan-in) and is not wired into `worker_main.py`.

*Confidence: `EXTRACTED`.*

---

## Cross-cutting call invariants (all flows)

- Every use case returns `Result[Output, AppError]` (`shared/result.py`); routers translate errors via `http_error` → `AppError` code+status mapping.
- Every data path passes through a `Port` interface; adapters implement the concrete SQLAlchemy/Redis/R2 call.
- Tenant scoping applied in the request middleware (API) and read from `TenantContext` in repos (e.g., `login_with_password_use_case.py:143`, `engine.py` `register_tenant_schema`).
- The graph records 1,675 `calls` edges (top caller hubs: `deps_core.py`, `bootstrap_features.py`, `setup_features()`), confirming the DI layer is the call hub for the entire system.

---

## 9. Call-Flow Findings (severity / impact / recommendation)

| # | Finding | Severity | Impact | Recommendation |
|---|---|---|---|---|
| C1 | All call flows pass through the DI hub (`deps_core.py`, `setup_features()`); a change there stalls every flow | high | single point of failure for all three entry surfaces | Split `setup_features()` per domain (REFACTORING R8) and type the resolver (R9) |
| C2 | Login flow reads users from two adapters (`sqlalchemy_user_account_repo.py` **or** `sqlalchemy_user_repo.py`) | high | auth calls behave differently depending on which repo the container resolves | Finish central-user cutover, delete legacy repo (R11) |
| C3 | Refresh-token reuse detection is implemented but no automated test covers the race | medium | undetected token-theft vector | Add reuse-detection tests + audit rows (R21) |
| C4 | Worker loops (`run_*_loop`) each push tenant context ad hoc | high | cross-tenant leakage if a loop forgets push/pop | Tenant-guard wrapper on every loop (R18) |
| C5 | Telegram handlers reuse the same use cases but are 0% tested | high | silent bot regressions | Handler tests (R22) |
| C6 | `repo_comparison_job.py` is dead/unwired | low | conceptual load only | Delete (R1) |
| C7 | Harvest/download fan-out has no shared semaphore in most flows | medium | unbounded concurrent external calls | Shared `asyncio.Semaphore` (R16) |
| C8 | Backup loop (`pg_dump`) timing/pipeline unverified at scale | medium | backup restore failure at production size | Load-test backup/restore (R20) |

*Confidence: call-chain tracing `EXTRACTED`; severity/impact judgments `INFERRED`.*
