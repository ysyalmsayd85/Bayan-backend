BAYAN — Architectural Isolation, Reliability and Fault-Tolerance Engineering

Mission

Refactor the Bayan application to ensure that the core platform remains fully operational even when the Book Import and Harvest subsystem is unavailable, disabled, or experiencing failures.

The Book Import subsystem must become an independently managed service.

Primary requirement: Book Import failures must never bring down the core Bayan platform.

Phase 1 — Repository Audit

Before making any changes:

1. Inspect the complete project architecture.
2. Identify API, Telegram Bot, database, Redis, background workers, and import services.
3. Map all dependencies between core services and Book Import.
4. Identify startup scripts, shutdown scripts, process managers, and automatic restart mechanisms.
5. Locate every "curl_cffi" import and usage.
6. Review existing tests and project configuration.
7. Identify existing architectural problems and document the root causes.

Do not modify files before completing this audit.

Phase 2 — Isolate Book Import

Separate Book Import from the core application.

Requirements:

- Independent startup and shutdown.
- Independent health checks.
- Independent configuration.
- Independent error handling.
- Independent dependency loading.
- Independent task execution.
- No mandatory Book Import dependency during API or Bot startup.
- Use lazy imports where appropriate.

Disabling Book Import must not affect any core functionality.

Phase 3 — Dependency Reliability

Investigate and fix "curl_cffi" compatibility with the actual Python environment and Termux/Android.

Requirements:

- Do not import optional dependencies at core application startup.
- Handle missing optional dependencies gracefully.
- Provide compatible alternatives where technically appropriate.
- Preserve existing source-specific functionality.
- Never silently report failed downloads as successful.

Phase 4 — Fault Isolation

Implement proper fault isolation:

- One failed source must not disable other sources.
- All failed sources must disable only Book Import.
- Import Worker crashes must not affect API or Telegram Bot.
- Extraction failures must not terminate unrelated tasks.
- Background exceptions must be contained and reported.

Implement:

- Circuit Breakers.
- Exponential Backoff.
- Maximum Retry Limits.
- Operation Timeouts.
- Independent service health monitoring.

Phase 5 — Graceful Shutdown

Fix the existing Worker shutdown problem.

Requirements:

- Correct SIGTERM and SIGINT handling.
- Stop accepting new jobs during shutdown.
- Finish or safely cancel active jobs.
- Close HTTP sessions and database connections.
- Properly terminate asynchronous tasks and threads.
- Enforce a configurable shutdown timeout.
- Prevent orphaned and duplicate worker processes.

Phase 6 — Independent Configuration

Implement and document:

BOOK_IMPORT_ENABLED=false

When disabled:

- Do not start the Import Worker.
- Do not load unnecessary import dependencies.
- Do not initialize import-specific services.
- Keep API, Bot, Redis, and database operations available.
- Allow independent reactivation without restarting unrelated components.

Phase 7 — Testing

Add and execute tests proving:

1. API starts without curl_cffi.
2. Telegram Bot starts with Book Import disabled.
3. Core services remain operational when every import source fails.
4. Import Worker crashes do not terminate API.
5. Import Worker crashes do not terminate Telegram Bot.
6. Retry loops are bounded.
7. SIGTERM and SIGINT trigger graceful shutdown.
8. No orphaned worker processes remain.
9. Book Import can be independently enabled and disabled.
10. Existing application tests continue to pass.

Test the actual Termux environment wherever possible.

Phase 8 — Deployment and Documentation

Update relevant startup scripts and operational documentation.

Provide separate commands for:

- Starting core services.
- Starting Book Import.
- Stopping Book Import.
- Checking individual service health.
- Restarting Book Import independently.

Strict Safety Requirements

- Preserve all existing user data.
- Never delete the database or book files.
- Never expose secrets or credentials.
- Do not modify .env without explicit necessity.
- Do not perform arbitrary dependency upgrades.
- Create backups before sensitive modifications.
- Preserve existing functionality.
- Do not claim tests passed unless they were actually executed.
- Do not push changes to GitHub without explicit authorization.

Final Deliverables

Provide:

1. Root-cause analysis.
2. Architectural changes.
3. Complete list of modified files.
4. Dependency compatibility report.
5. Test results.
6. Termux compatibility report.
7. Startup and shutdown instructions.
8. Remaining issues and limitations.

Definition of Done

Bayan must continue operating normally with Book Import completely disabled, even when curl_cffi is missing and all book sources are unavailable.
