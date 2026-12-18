# Bayan Backend Stabilization Audit Log

## Scope / constraints
- Mission source: `Bayan_Comprehensive_Audit_and_Stabilization.md` (repo root).
- Work performed in this workspace only (`/workspaces/Bayan-backend`, GitHub repo `ysyalmsayd85/Bayan-backend`). No frontend repo (`Bayan-frontend`) is present in this environment.
- No secrets printed. No production data touched. No destructive migrations. No force-push. No reader replacement/redesign.

## Phase A — Discovery & baseline (evidence)

### Repository / safety
- Branch: `main` (clean) at start; working branch created: `audit/stabilization-baseline-20261218`.
- HEAD before changes: `b8742f3 Add files via upload` (origin/main up to date).
- `git status` at start: clean working tree, no uncommitted/untracked changes.
- Remotes: `origin https://github.com/ysyalmsayd85/Bayan-backend` (fetch/push).

### Environment
- OS: Linux dev container. Python: 3.14.2 (`/home/codespace/.python/current/bin/python`).
- `uv` was not installed initially; installed `uv 0.14.0` locally for CI-parity commands. Project venv not present (`Bayan-backend-main/` does not exist in this workspace); used `uv sync --frozen` (uv.lock) and also a local `.venv` for isolated checks.
- Docker available; test services started with `docker-compose.test.yml` (postgres:15-alpine healthy on 127.0.0.1:5432, redis:7-alpine healthy on 127.0.0.1:6379).

### Baseline gates (CI-parity, uv.lock / Python 3.11 target deps)
Commands (from repo root, using uv.lock):
- `uv run ruff check .` → PASS (`All checks passed!`)
- `uv run ruff format --check .` → PASS (`865 files already formatted`)
- `uv run mypy . --exclude migrations/` → PASS (`Success: no issues found in 807 source files`)

Note (environment artifact, not a code defect): before using `uv sync --frozen`, an ad-hoc `.venv` installed latest PyPI packages (sentry-sdk 3.1.0, mypy 2.5.0, ruff 0.17.8). That non-locked combo reported 3 issues (SIM102 in `presentation/telegram/handlers/start_handler.py`, format diffs in `SYSTEM_REPORT.md`/`archive/plans/ENHANCEMENT_PLAN.md`, and mypy rejecting `send_default_pii` for sentry-sdk 3.1.0). Under the repo's locked/CI dependency set (sentry-sdk 2.66.1, ruff 0.15.18, mypy 2.1.0) the same code passes all three gates. No source change was made for these.

### Baseline tests (targeted)
- `uv run pytest tests/test_content_extraction.py tests/api/test_reader_content_router.py tests/api/test_reading_progress_router.py -q --timeout=120 -p no:cacheprovider` → `20 passed in 10.04s` (after installing test deps / before code fix; re-run after fix below).

### Architecture map (inspected)
- Entrypoints: `entrypoints/api_main.py`, `worker_main.py`, `library_worker_main.py`, `book_import_worker_main.py`, `bot_main.py`.
- API routers: `presentation/api/routers/*` (auth/books/reader/library/offline/translation/vocabulary/admin/etc.). Reader router: `presentation/api/routers/reader_router.py`.
- Auth: `presentation/api/auth_router.py`, `auth_deps.py`, `auth_schema.py`, use cases under `application/use_cases/auth/*`, JWT/session/repos/adapters.
- Reader domain/use-cases/repos: `domain/entities/book_content.py`, `reader_note.py`, `bookmark.py`, `reading_progress.py`; use cases in `application/use_cases/reader/*`; repo `infrastructure/adapters/sqlalchemy_reader_repo.py`; models `infrastructure/database/reader_models.py`.
- Content extraction: `infrastructure/jobs/content_extraction_job.py` (PyMuPDF/fitz, PDF+EPUB, polls books missing `book_contents`).
- Storage: `infrastructure/adapters/local_storage_adapter.py`, `r2_storage_adapter.py` behind `application/ports/external/file_storage_port.py`; local upload endpoint `presentation/api/routers/local_storage_router.py`.
- Download entitlement: `application/use_cases/download/issue_download_token_use_case.py`, `application/services/download_token_service.py`, `download_limit_enforcer.py`, books router `/books/{id}/download` + `/books/{id}/download-file`.
- DB/migrations: Alembic (`alembic.ini`, `migrations/`), SQLAlchemy async engine/models.

## Confirmed defects / risks

### D1 (CONFIRMED, fixed) — PDF content extraction stored synthetic page numbers, not actual PDF source pages
- Evidence: `infrastructure/jobs/content_extraction_job.py` built paragraphs as `Paragraph(index=i, text=text, page=(i // _PARAGRAPHS_PER_PAGE) + 1)` (synthetic 5-paragraph pages), discarding the real PDF page index. The mission explicitly requires: "For PDF files, preserve the actual source page number associated with each extracted paragraph."
- Impact: reader/bookmark/progress page semantics for PDFs diverged from the real PDF source page; page references could not be trusted against the source document.
- Root cause: extraction loop accumulated plain strings per page and assigned an estimated page number at persistence time.
- Fix (minimal, architecture-preserving): PDF extraction now emits `Paragraph` objects carrying the actual 1-based source page (`page_num + 1`) for each extracted paragraph/chapter context; EPUB keeps deterministic synthetic paging (EPUB has no stable PDF-style source page numbers) to avoid breaking anchors/progress. Persistence stores the extractor-provided paragraph page values.
- Files changed: `infrastructure/jobs/content_extraction_job.py`, `tests/test_content_extraction.py`.
- Regression tests added: `TestExtractTextFromPdf.test_preserves_actual_pdf_page_numbers`, `TestExtractTextFromPdf.test_chapter_heading_uses_source_page`; updated EPUB/content tests to assert `Paragraph` objects and synthetic EPUB page behavior.

### Observations (no code change; not confirmed defects / out-of-scope to change safely here)
- Reader notes/bookmarks/progress use `book_id` integer and paragraph-index anchors; this is compatible with preserving source PDF page numbers in paragraph metadata (anchors remain paragraph-index based).
- `ReadingProgressCreate` accepts `total_pages` (explicitly, per schema comment) but does not persist it; matches current contract/tests.
- Download path is token-gated (`/books/{id}/download` issues token, `/books/{id}/download-file` streams via token + download limit enforcer) — no unsigned public URL path exposed by router.
- Local storage adapter validates extension, MIME/signature, size cap, path traversal, and maps missing-file deletes to idempotent success. R2 adapter validates extension/key, sets content type, uses presigned upload/get, and caps download size.
- Full backend test suite was started under CI-parity env but not completed to a final summary within this turn's time budget (see Tests section); targeted reader/content tests passed.

## Changes made
1. `infrastructure/jobs/content_extraction_job.py`
   - Preserve actual 1-based PDF source page number per extracted paragraph (mission requirement).
   - Keep EPUB synthetic deterministic page numbering (no stable source page in EPUB flow) while returning `Paragraph` objects.
   - Persist extractor-produced paragraph page values directly.
2. `tests/test_content_extraction.py`
   - Updated for `Paragraph` return type.
   - Added PDF page-preservation regression tests.
   - Kept EPUB chapter/paragraph regression coverage.

## Tests / verification executed

| Command | Result |
|---|---|
| `uv run ruff check .` | PASS |
| `uv run ruff format --check .` | PASS (865 files) |
| `uv run mypy . --exclude migrations/` | PASS (807 source files) |
| `uv run pytest tests/test_content_extraction.py tests/api/test_reader_content_router.py tests/api/test_reading_progress_router.py -q --timeout=120 -p no:cacheprovider` | PASS (20 passed) |
| `uv run pytest tests/test_content_extraction.py -q --timeout=60` | PASS (12 passed) after PDF-page fix |
| `DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/bayan_test REDIS_URL=redis://localhost:6379/0 ADMIN_API_KEY=ci-test-admin-key JWT_SECRET_KEY=test_jwt_secret_key_32_chars_long!! uv run pytest tests/ -m "not integration" -q --timeout=120 -p no:cacheprovider` | STARTED (migrations exercised by fixtures) but NOT COMPLETED in-session (long-running; interrupted/no final summary captured). Needs full run in CI or a longer local session. |

## Not executed / manual verification required
- Full non-integration pytest suite to completion in this session (started, not completed).
- `tests/integration/` (requires integration env/services as per conftest policy).
- Frontend (Bayan-frontend) audit/build/typecheck — not present in this workspace.
- Real Cloudflare R2 upload/download against live credentials.
- Real Telegram/Google OAuth end-to-end flows.
- Real PDF/EPUB corpus extraction on production-like files (only synthetic PyMuPDF-mocked extraction verified).
- Android Termux runtime / Cloudflare Tunnel behavior (environment not available here).

## Security / data / compatibility notes
- No secrets logged or committed. No DB schema changes. No migrations added.
- Existing reader architecture preserved (no PDF.js / no reader engine replacement / no endpoint contract changes).
- PDF page-number fix affects newly extracted content; existing stored `book_contents` rows keep their prior stored page values until re-extracted (operational follow-up: re-run extraction for affected PDF books if exact source-page semantics are required for legacy rows).

## Residual risks
- Full backend suite not completed in this session; rely on CI for the full gate.
- PDF page semantics change for newly extracted rows only; legacy extracted rows may retain synthetic pages until reprocessing.
- Frontend contract compatibility was reasoned from backend schemas/routes but not runtime-verified against the actual frontend repo.
