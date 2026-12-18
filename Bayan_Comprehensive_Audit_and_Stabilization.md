# BAYAN PROJECT — COMPREHENSIVE SYSTEM AUDIT, BUG FIXING, AND STABILIZATION MISSION

## 1. Mission Objective

You are responsible for performing a comprehensive engineering audit, debugging, repair, and stabilization of the entire Bayan platform.

Your primary objective is to make Bayan as stable, reliable, secure, and production-ready as reasonably achievable.

This is a maintenance and stabilization mission, NOT a redesign or a rewrite.

You must inspect the existing implementation, identify real defects, understand their root causes, implement appropriate fixes, and verify those fixes through tests.

Do not merely produce a report or recommendations. You are expected to perform the authorized repairs in the working repository.

**Critical product decision: KEEP THE ORIGINAL BAYAN READER.**

Do not replace, redesign, or rebuild the existing reader.

Do not introduce PDF.js or another PDF viewing engine.

Do not remove, simplify, or disable any existing reader functionality.

Preserve the current architecture and improve its reliability.

## 2. Project Architecture

Bayan consists of two main repositories:

Backend:
https://github.com/ysyalmsayd85/Bayan-backend

Frontend:
https://github.com/ysyalmsayd85/Bayan-frontend

The current development environment includes:

- Backend: FastAPI / Python.
- Backend development environment: Android Termux.
- Backend project directory: `~/bayan/app`.
- Python virtual environment: `~/bayan/venv`.
- Frontend: Next.js / React / TypeScript.
- Frontend deployment: Vercel.
- Public backend connectivity: Cloudflare Tunnel.
- File storage: Local storage and Cloudflare R2 adapters.
- Database: Existing project database and persistence architecture.

Known backend startup command:

`~/bayan/venv/bin/python -m uvicorn entrypoints.api_main:app --host 127.0.0.1 --port 8000`

Important: The backend has previously reached a working state, with successful local and public HTTP 200 responses through Cloudflare Tunnel.

Preserve that working state.

Do not assume the local Termux checkout and GitHub main branch are identical.

## 3. Mandatory Safety Rules

Before changing anything:

1. Inspect the current Git branch.
2. Record the current commit SHA.
3. Run `git status` and identify all modified and untracked files.
4. Identify local changes that have not been committed or pushed.
5. Inspect the existing project structure.
6. Create a safe backup or isolated working branch.
7. Establish a baseline of existing tests and application behavior.

Never:

- Overwrite uncommitted user changes.
- Reset the repository without explicit authorization.
- Force-push.
- Modify production data.
- Delete existing features.
- Change authentication architecture unnecessarily.
- Perform destructive database migrations without approval.
- Expose secrets, API keys, tokens, or credentials.
- Replace working implementations simply because another library is available.
- Make broad refactoring changes unrelated to verified defects.

If a potentially destructive change is necessary, stop and explain the risk before proceeding.

## 4. Preserve the Original Reader

The existing Bayan reader is a core product feature.

Maintain its current architecture and functionality.

Audit and repair the following features:

- Text rendering and paragraph navigation.
- Reading progress persistence.
- Bookmarks.
- Notes.
- Text highlighting and all existing highlight colors.
- Text selection.
- Text sharing.
- Full paragraph translation.
- Selected-text translation.
- Individual word translation.
- Vocabulary details and saved vocabulary.
- Audio pronunciation.
- Audio playback speed controls.
- Table of contents and chapter navigation.
- Reader themes.
- Font size and reading appearance settings.
- Brightness controls, where supported.
- Arabic and RTL rendering.
- Long-book performance and virtualization.
- Existing offline reading behavior.
- Reader state persistence and restoration.

Inspect the integration between:

- `components/reader/`
- `lib/hooks/use-reader.ts`
- `lib/stores/reader-store.ts`
- `lib/api/reader.ts`
- `lib/types/reader.ts`

Also inspect the corresponding backend reader APIs, services, database models, and persistence logic.

Every existing reader feature must remain functional.

Do not assume a feature works simply because its component exists. Trace its complete frontend-to-backend execution path.

## 5. Backend Comprehensive Audit

Inspect the entire backend, including:

### Application architecture
- FastAPI application initialization.
- Routers and endpoint registration.
- Application services and business logic.
- Domain models and validation.
- Repository implementations.
- Dependency injection.
- Middleware.
- Configuration management.
- Background jobs.
- Error handling.
- Logging and observability.

### Authentication and authorization
- Registration.
- Login.
- Logout.
- Token creation and validation.
- Token expiration and refresh.
- Password hashing.
- User permissions.
- Tenant isolation, where applicable.
- Protected endpoint behavior.
- Session persistence.

Look for authentication failures, redirect loops, incorrect token handling, inconsistent authorization, and security vulnerabilities.

### Database
- Database connections.
- Transaction management.
- Queries and relationships.
- Data consistency.
- Migration history.
- Missing indexes.
- Incorrect constraints.
- Race conditions.
- Connection lifecycle and resource cleanup.

Never alter existing data structures without understanding their impact on existing records.

### Book management
- Book upload.
- Book metadata.
- File validation.
- Content extraction.
- Book processing jobs.
- Reading content retrieval.
- Download authorization.
- File deletion and cleanup.

### PDF content extraction

Inspect:

`infrastructure/jobs/content_extraction_job.py`

The current implementation may assign estimated page numbers using a fixed paragraph count.

Verify this behavior.

For PDF files, preserve the actual source page number associated with each extracted paragraph.

Do not assume EPUB pagination is equivalent to PDF pagination.

Verify that correcting page numbers does not break existing reader anchors, bookmarks, notes, highlights, or reading progress.

Keep PyMuPDF as the current extraction library unless a demonstrated technical defect justifies a change.

Do not introduce unnecessary PDF libraries.

### File storage

Inspect both:

- `infrastructure/adapters/local_storage_adapter.py`
- `infrastructure/adapters/r2_storage_adapter.py`

Verify:

- Upload integrity.
- Download integrity.
- Object existence checks.
- Storage error handling.
- File cleanup.
- Authorization.
- Streaming behavior.
- Content type handling.
- File size validation.
- Safe file naming.
- Correct handling of missing files.

Preserve compatibility between local storage and Cloudflare R2.

## 6. Frontend Comprehensive Audit

Inspect the entire Next.js application.

Check:

- Application routing.
- Authentication state.
- Login and logout.
- Protected routes.
- API integration.
- API base URL configuration.
- Environment variables.
- Request and response validation.
- Error handling.
- Loading states.
- Empty states.
- Form validation.
- State management.
- Browser storage.
- Data synchronization.
- Responsive layouts.
- Arabic language support.
- RTL layout.
- Accessibility.
- Runtime errors.
- Hydration errors.
- TypeScript errors.
- React rendering problems.
- Memory leaks.
- Unnecessary network requests.

Pay special attention to:

- Login redirects.
- Session restoration after refresh.
- Expired authentication tokens.
- Reader state restoration.
- API failures.
- Frontend/backend response compatibility.
- Vercel production configuration.

Do not introduce breaking changes to existing frontend routes or API contracts.

## 7. API Contract Verification

Compare every important frontend API call against its actual backend implementation.

Verify:

- Endpoint paths.
- HTTP methods.
- Request payloads.
- Response schemas.
- Authentication requirements.
- Error response formats.
- Pagination.
- Optional fields.
- Data types.
- Status codes.

Identify mismatches and fix them at the appropriate layer.

Do not hide backend errors by introducing frontend fallbacks that silently return incorrect data.

Do not change API contracts unnecessarily.

If an API contract must change, update all dependent frontend and backend components and add regression tests.

## 8. Security Audit

Check for:

- Unauthorized data access.
- Broken access control.
- Insecure direct object references.
- Tenant data leakage.
- Unsafe file uploads.
- Path traversal.
- Injection vulnerabilities.
- Improper CORS configuration.
- Incorrect trusted-host configuration.
- Exposed secrets.
- Weak token validation.
- Insecure password handling.
- Missing request validation.
- Information leakage in error messages.
- Unsafe logging of personal information.

Preserve the existing Cloudflare Tunnel configuration and trusted host requirements.

Never print secret environment variable values in logs or audit reports.

Do not weaken security controls to make an endpoint work.

## 9. Performance and Reliability

Investigate:

- Slow database queries.
- N+1 query patterns.
- Large file memory consumption.
- Unnecessary file loading.
- Long-running synchronous operations.
- Background job failures.
- Resource leaks.
- Excessive API requests.
- Large frontend bundles.
- Reader performance with large books.
- Unnecessary rerenders.
- Network timeouts.
- Retry behavior.
- Cloudflare Tunnel disconnections.

Remember that the backend runs in an Android Termux environment.

Avoid introducing unnecessarily heavy dependencies or resource-intensive processes.

Do not add OCR infrastructure or a new PDF rendering engine as part of this mission.

Prioritize reliability and resource efficiency.

## 10. Testing Requirements

Build a meaningful verification suite around the existing architecture.

### Backend tests
- Unit tests.
- Service tests.
- API integration tests.
- Authentication tests.
- Authorization tests.
- Reader tests.
- Book upload and download tests.
- Storage adapter tests.
- Content extraction tests.
- Database consistency tests.

### Frontend tests
- TypeScript compilation.
- Production build.
- Component tests where appropriate.
- Authentication flow tests.
- API integration tests.
- Reader functionality tests.
- RTL and Arabic rendering checks.
- State persistence tests.

### Regression tests

Every confirmed bug that is fixed should receive a regression test whenever practical.

Do not remove failing tests just to obtain a green test report.

Do not claim tests passed unless you actually executed them and inspected their results.

Clearly distinguish:

- Tests passed.
- Tests failed.
- Tests skipped.
- Tests not executed.
- Features requiring manual verification.

## 11. Dependency Management

Review Python and JavaScript dependencies.

Check for:

- Incompatible versions.
- Unnecessary packages.
- Duplicate functionality.
- Known security vulnerabilities.
- Unpinned or unstable dependencies.
- Incorrect dependency declarations.

Keep the dependency footprint appropriate for the Termux environment.

Do not perform unnecessary major-version upgrades.

Do not upgrade Python, Next.js, FastAPI, or other major dependencies without a specific compatibility reason and appropriate tests.

Keep `pyproject.toml` and `requirements.txt` consistent where appropriate.

## 12. Implementation Strategy

Work in controlled phases.

### Phase A — Discovery and baseline

- Inspect both repositories.
- Identify the actual working branches and commits.
- Review existing tests.
- Build a system dependency map.
- Identify confirmed defects.
- Classify issues by severity and impact.

Do not modify code until the baseline and risks are understood.

### Phase B — Critical defects

Fix issues involving:

- Authentication.
- Data corruption.
- Unauthorized access.
- Application startup.
- Database failures.
- Broken API contracts.
- Book access.
- Reader functionality.

### Phase C — Core functionality

Fix:

- Reader behavior.
- Book processing.
- Storage.
- Translation and vocabulary integration.
- Audio integration.
- Notes and bookmarks.
- Reading progress.
- Frontend/backend synchronization.

### Phase D — Reliability and performance

Address verified performance issues, resource leaks, configuration problems, and operational failures.

### Phase E — Full regression verification

Run relevant backend and frontend tests.

Run production builds.

Verify critical end-to-end workflows.

Compare application behavior against the initial baseline.

### Phase F — Stabilization report

Prepare a final report detailing:

- Every confirmed defect discovered.
- Root cause of each defect.
- Files modified.
- Changes implemented.
- Tests executed.
- Test results.
- Remaining limitations.
- Security findings.
- Performance improvements.
- Deployment requirements.
- Any database migration requirements.
- Any manual verification still required.

## 13. Strict Change Management

Keep changes minimal, targeted, and traceable.

Prefer small logical commits.

Do not combine unrelated fixes into a single massive refactor.

Preserve the original architecture wherever practical.

Before changing shared interfaces, inspect all callers and dependent components.

Before modifying database schemas, verify migration compatibility and backup requirements.

Before deployment, ensure the working version can be restored.

Never push directly to the production branch without authorization.

Do not deploy to production automatically.

## 14. Definition of Done

The mission is complete only when:

1. The original Bayan reader remains intact.
2. Existing reader functionality has been preserved and verified.
3. Critical backend defects have been fixed.
4. Frontend/backend API contracts are consistent.
5. Authentication and authorization work correctly.
6. Book upload, processing, reading, and downloads work correctly.
7. Local storage and R2 behavior are verified.
8. Arabic and RTL functionality remain correct.
9. Existing data is preserved.
10. No known critical or high-severity defects remain unaddressed.
11. Relevant backend tests pass.
12. Frontend TypeScript checks and production build pass.
13. Regression tests cover the important fixes.
14. The application can start and operate using its intended configuration.
15. Deployment and rollback instructions are documented.

Do not promise that software is completely bug-free. Report any remaining risks honestly.

## 15. Final Instructions

Act as a senior full-stack engineer responsible for maintaining a real production system.

Be precise, conservative, and evidence-driven.

Understand the existing code before changing it.

Fix root causes rather than symptoms.

Preserve existing user data, product functionality, and working infrastructure.

**MOST IMPORTANT: KEEP THE ORIGINAL BAYAN READER AND ALL ITS EXISTING FEATURES. DO NOT REPLACE IT WITH PDF.JS OR ANOTHER READER ENGINE.**

The goal is not to make Bayan different.

The goal is to make the existing Bayan system work correctly, consistently, securely, and reliably.

Begin with the complete audit and baseline report. Then proceed with safe, authorized repairs, phase by phase.
