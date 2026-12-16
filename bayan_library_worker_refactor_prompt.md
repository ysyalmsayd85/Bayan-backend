# Engineering Task: Safely Separate Library Content Extraction into an Independent Worker

## 1. Project Context

You are working on an existing Python backend project named **Bayan**.

Project directory:

``` text
~/bayan/app
```

The project uses:

-   Python 3.11+
-   Async SQLAlchemy
-   PostgreSQL
-   Pydantic Settings
-   An existing background worker architecture
-   Repository and ports-based architecture
-   Local filesystem storage and Cloudflare R2 storage
-   PyMuPDF (`fitz`) for PDF/EPUB text extraction

Your task is to separate book content extraction from the existing Core
Worker into a dedicated **Library Worker**, without breaking existing
functionality, application initialization, database access, storage
behavior, or unrelated background jobs.

This is an architectural refactoring, not a rewrite.

Preserve existing behavior unless a change is explicitly required below.

------------------------------------------------------------------------

# 2. Primary Architectural Objective

Establish two independent background processes.

### A. Core Worker

Existing entrypoint:

``` text
entrypoints/worker_main.py
```

It must continue handling its existing responsibilities, including:

-   Harvest queue processing
-   Daily discovery
-   Account purge
-   Provider refresh
-   Session cleanup
-   Monitoring evaluation
-   Existing health and lifecycle responsibilities
-   Any other existing non-library background jobs

It must no longer import, initialize, schedule, or execute the book
content extraction job.

Remove only the content extraction responsibility. Do not remove or
alter unrelated worker functionality.

### B. Library Worker

Create:

``` text
entrypoints/library_worker_main.py
```

This process must be responsible for:

-   Initializing the minimum required database infrastructure
-   Initializing the configured file storage adapter
-   Initializing the repositories required by content extraction
-   Running `run_content_extraction_loop`
-   Handling SIGINT/SIGTERM correctly
-   Gracefully shutting down its loop and database engine
-   Logging startup, shutdown, and failures

It must not initialize unrelated Core Worker dependencies.

In particular, it must not depend on:

-   Telegram bot initialization
-   `FakeBot`
-   `setup_dependencies()`
-   `setup_core()`
-   Authentication services
-   LLM services
-   Redis services, unless a verified direct dependency proves they are
    strictly required
-   Harvesting or discovery infrastructure
-   Monitoring services
-   Unrelated application-wide bootstrap operations

Do not introduce unnecessary abstractions or duplicate the existing
application bootstrap architecture.

------------------------------------------------------------------------

# 3. Mandatory Investigation Before Editing

Do not start modifying files until you have inspected the relevant
implementation and tests.

First, inspect the following files and their dependency relationships.

## A. Existing worker lifecycle

``` text
entrypoints/worker_main.py
entrypoints/_lifecycle.py
entrypoints/api_main.py
```

Inspect:

-   Imports
-   Main startup function
-   Dependency initialization
-   Database initialization
-   Signal handlers
-   Shutdown event handling
-   Background task creation
-   Task cancellation and awaiting
-   Database disposal
-   Telemetry and Sentry initialization/shutdown
-   Health server lifecycle
-   Exception handling

Identify exactly how the current worker initializes and tears down its
dependencies.

Do not copy the entire Core Worker initialization into the Library
Worker.

Reuse existing lifecycle utilities only where appropriate.

## B. Content extraction job

``` text
infrastructure/jobs/content_extraction_job.py
```

Inspect the complete file, especially:

-   Module-level imports
-   `_extract_text_from_pdf`
-   `_extract_text_from_epub`
-   `_extract_content`
-   `_find_books_needing_extraction`
-   `run_content_extraction_loop`
-   Shutdown handling
-   Retry/backoff behavior
-   Logging and exception handling
-   Temporary-file cleanup

Understand every dependency before changing the job.

## C. Database infrastructure

``` text
infrastructure/database/engine.py
infrastructure/database/reader_models.py
infrastructure/database/book_models.py
config/settings.py
```

Inspect:

-   `init_db_engine`
-   `get_async_session_factory`
-   `get_async_engine`
-   `close_db_engine`
-   Database URL handling
-   Read/write engine configuration
-   ORM model relationships
-   Database initialization requirements

The Library Worker must use the existing database engine infrastructure.

Do not introduce a second independent SQLAlchemy engine implementation.

Do not change database schemas or migrations for this task.

## D. Repository implementations and interfaces

Inspect:

``` text
application/ports/repositories/book_repo.py
application/ports/repositories/reader_repo.py
infrastructure/adapters/sqlalchemy_book_repo.py
infrastructure/adapters/sqlalchemy_reader_repo.py
domain/entities/book_content.py
```

Inspect constructors, method signatures, type annotations, and database
conversions.

Pay particular attention to the `book_id` type mismatch described below.

## E. Storage infrastructure

Inspect:

``` text
infrastructure/adapters/local_storage_adapter.py
infrastructure/adapters/r2_storage_adapter.py
infrastructure/bootstrap_core.py
infrastructure/bootstrap_features.py
config/settings.py
```

The existing storage configuration has these confirmed characteristics:

-   `STORAGE_BACKEND` supports `local` and `r2`.
-   Local storage is initialized with
    `LocalStorageAdapter(base_path=...)`.
-   Local storage path is obtained from `STORAGE_PATH`.
-   The existing default path is `./data/storage`.
-   R2 storage supports `R2StorageAdapter.from_settings(settings)`.

The Library Worker must use the same storage configuration and object
access behavior as the existing application.

Do not hardcode a different storage path.

Do not accidentally create a new local storage directory unrelated to
the existing one.

Do not duplicate R2 configuration logic if an existing reusable factory
is available.

Inspect how the existing bootstrap selects and initializes the storage
adapter before implementing the new worker.

Both `local` and `r2` modes must remain supported.

## F. Tests and configuration

Inspect:

``` text
tests/
pyproject.toml
```

Find existing tests covering:

-   Content extraction
-   PDF extraction
-   EPUB extraction
-   Reader repository behavior
-   Book content persistence
-   Database initialization
-   Storage adapter initialization
-   Worker startup and shutdown
-   Worker isolation
-   Settings validation

Inspect test fixtures and mocking patterns before writing new tests.

Do not install additional packages unless the investigation proves an
existing required dependency is genuinely missing and cannot be avoided.

------------------------------------------------------------------------

# 4. Required Code Changes

Implement the following changes only after completing the investigation.

## Change 1: Remove eager PyMuPDF import

Current issue:

`content_extraction_job.py` imports:

``` python
import fitz
```

at module level.

This makes importing the extraction job depend immediately on PyMuPDF.

Move the import into the PDF/EPUB extraction execution path.

Requirements:

-   Import PyMuPDF only when extraction is actually requested.
-   Importing `content_extraction_job.py` must not require importing
    PyMuPDF.
-   Preserve existing PDF and EPUB extraction behavior.
-   Preserve chapter detection and paragraph extraction logic.
-   Preserve current error handling where appropriate.
-   Ensure a missing PyMuPDF dependency produces an observable,
    actionable error rather than silently pretending extraction
    succeeded.

Add a test proving that importing the extraction job does not import
`fitz`.

Do not change the extraction algorithms unnecessarily.

## Change 2: Fix the BookContent ID type mismatch

Current domain entity:

``` python
@dataclass(frozen=True)
class BookContent:
    book_id: str
```

Database model:

``` python
class BookContentModel(Base):
    __tablename__ = "book_contents"

    book_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("books.id", ondelete="CASCADE"),
        primary_key=True,
    )
```

The domain representation is a string, while the database column is an
integer.

Inspect all callers and repository interfaces before choosing the final
implementation.

The preferred boundary behavior is:

-   Keep the domain entity's existing `book_id: str`.
-   Convert a valid domain book ID to `int` when querying or creating
    `BookContentModel`.
-   Convert the ORM integer ID to `str` when constructing `BookContent`.
-   Keep repository method signatures consistent with their existing
    ports and callers.
-   Do not silently accept invalid IDs.
-   Handle invalid numeric conversion consistently with the repository's
    established error conventions.

Review both methods:

``` python
get_book_content(...)
upsert_book_content(...)
```

Also inspect other code that calls these methods.

Do not change the database column type.

Do not create a migration.

Do not change unrelated book IDs or repository contracts.

Add tests covering successful conversion in both directions and invalid
IDs.

## Change 3: Make database query failures visible to the extraction loop

Current `_find_books_needing_extraction` behavior catches all
exceptions, logs an error, and returns an empty list.

This is incorrect because it makes a database failure indistinguishable
from a state where no books need extraction.

The extraction loop already has consecutive error tracking and
exponential backoff.

Change the query function so that database failures propagate to the
loop.

Requirements:

-   Preserve the existing SQL query semantics.
-   Preserve the current result shape:

``` python
list[tuple[str, str]]
```

-   Preserve the existing filtering and ordering behavior.
-   Log failures with useful exception information.
-   Re-raise the exception after logging.
-   Do not return an empty list when the database query fails.
-   Allow the existing retry/backoff mechanism in
    `run_content_extraction_loop` to handle the failure.

Add tests proving:

1.  A successful empty query returns an empty list.
2.  A successful query returns the expected book IDs and file URLs.
3.  A database exception propagates to the caller.
4.  The loop's existing error/backoff behavior remains functional.

Do not redesign the retry mechanism unless the tests reveal a concrete
defect.

## Change 4: Keep the extraction job independent from Core Worker initialization

The extraction job should depend only on the interfaces and
infrastructure it actually needs.

Inspect whether `BookRepo` is genuinely used by
`_find_books_needing_extraction`.

If it is unused, evaluate whether it can safely be removed from the
relevant function signatures and call chain.

Do not make unnecessary public API changes.

If removing the parameter would break established tests or callers,
retain it until a safe coordinated change is justified.

Do not introduce new application-wide initialization dependencies into
the extraction job.

------------------------------------------------------------------------

# 5. Implement the Independent Library Worker

Create:

``` text
entrypoints/library_worker_main.py
```

The new worker should be a small, explicit process entrypoint.

## Startup responsibilities

1.  Initialize basic logging using existing project conventions.
2.  Load settings through:

``` python
get_settings()
```

3.  Initialize the existing database engine using the existing database
    configuration.

Inspect how the API and existing bootstrap initialize the engine. Reuse
the correct existing configuration, including any read URL if required.

4.  Initialize the storage adapter using the same logic as the existing
    application:

For local storage:

``` python
storage_path = os.environ.get("STORAGE_PATH", "./data/storage")
file_storage = LocalStorageAdapter(base_path=storage_path)
```

For R2 storage:

``` python
file_storage = R2StorageAdapter.from_settings(settings)
```

This is illustrative. Prefer an existing reusable storage factory if one
exists and is suitable.

5.  Obtain the async session factory:

``` python
get_async_session_factory()
```

6.  Construct the repositories required by the extraction job.

For example:

``` python
reader_repo = SqlalchemyReaderRepo(session_factory)
```

Construct `SqlalchemyBookRepo` only if it is actually required by the
final extraction job interface.

7.  Create one `asyncio.Event` for shutdown.

8.  Install SIGINT and SIGTERM handling using the existing lifecycle
    utilities where appropriate.

9.  Start exactly one extraction loop:

``` python
await run_content_extraction_loop(
    ...,
    shutdown_event=shutdown_event,
)
```

Adapt arguments to the actual verified function signature.

## Shutdown responsibilities

On SIGINT or SIGTERM:

-   Set the shutdown event.
-   Allow the extraction loop to stop cleanly.
-   Await outstanding tasks.
-   Close the database engine using the existing `close_db_engine()`.
-   Flush or shut down telemetry only if the Library Worker explicitly
    initialized it.
-   Ensure cleanup runs even if startup or extraction fails.

Use `try/finally` and structured async task management where
appropriate.

Do not create orphaned background tasks.

Do not swallow cancellation exceptions.

Do not introduce a health server unless there is an established
operational requirement for this dedicated worker.

Keep the process simple.

------------------------------------------------------------------------

# 6. Modify the Existing Core Worker Safely

Modify:

``` text
entrypoints/worker_main.py
```

Requirements:

-   Remove the import of `run_content_extraction_loop`.
-   Remove only its scheduling/registration.
-   Remove any extraction-specific repository construction that becomes
    unused.
-   Preserve every other existing background task.
-   Preserve Core Worker startup and shutdown behavior.
-   Preserve its existing health endpoint and operational behavior.
-   Preserve signal handling.
-   Preserve database and dependency teardown.
-   Do not remove ReaderRepo if other Core Worker responsibilities still
    require it.
-   Do not remove shared initialization merely because the Library
    Worker no longer needs it.

The Core Worker must no longer perform book content extraction.

The Library Worker must be the only process responsible for this
extraction loop.

------------------------------------------------------------------------

# 7. Concurrency and Duplicate Processing

Investigate whether the current extraction query uses any of the
following:

-   Row-level locking
-   `FOR UPDATE SKIP LOCKED`
-   A claim/status column
-   A distributed lock
-   A lease mechanism

The current query appears to select books missing a `book_contents` row.

This means multiple simultaneous Library Worker instances could select
and process the same book.

For the initial implementation:

-   Run exactly one Library Worker instance.
-   Do not deploy multiple replicas.
-   Document this operational constraint clearly.
-   Do not introduce a database migration or locking subsystem unless
    necessary and separately justified.

However, inspect the upsert behavior and concurrent execution risks.

If the existing database constraints or repository implementation
already provide safe idempotency, document exactly how.

Do not claim that concurrent workers are safe without proving it.

If a future multi-worker design is necessary, describe a separate safe
approach using PostgreSQL row locking or an explicit claim/lease
mechanism.

Do not silently introduce that larger redesign into this task.

------------------------------------------------------------------------

# 8. Configuration and Deployment

Inspect existing deployment files and process definitions, including any
applicable:

-   Dockerfiles
-   Docker Compose files
-   systemd or process manager configuration
-   Render/Railway/Fly configuration
-   Deployment scripts
-   Environment templates
-   README worker instructions

Determine whether the Core Worker command is currently used by
deployment infrastructure.

Add the new Library Worker command to the appropriate deployment
documentation or process configuration only after verifying the existing
deployment model.

New command:

``` bash
python -m entrypoints.library_worker_main
```

Existing Core Worker command remains:

``` bash
python -m entrypoints.worker_main
```

Requirements:

-   Do not start two extraction loops.
-   Do not accidentally start the Library Worker automatically inside
    the Core Worker.
-   Do not change API startup.
-   Do not change database schema.
-   Document required environment variables.
-   Preserve existing storage backend configuration.
-   Explain that the initial deployment must run one Library Worker
    instance.

If deployment files are absent or deployment configuration is external,
document the required command instead of inventing a new deployment
platform.

------------------------------------------------------------------------

# 9. Required Tests

Add or update tests following existing project conventions.

At minimum, cover:

## Extraction job

-   Importing the job does not eagerly import `fitz`.
-   PDF extraction still works.
-   EPUB extraction still works.
-   Chapter extraction behavior remains correct.
-   Unsupported formats are skipped.
-   Download failures are handled correctly.
-   Empty extraction results are handled correctly.
-   Temporary files are cleaned up on success and failure.
-   Persistence errors are handled correctly.
-   Database query failures propagate to the extraction loop.
-   Empty query results are not treated as errors.

## Reader repository

-   Integer database IDs are converted to string domain IDs.
-   String domain IDs are converted to integers for ORM operations.
-   Invalid IDs are handled according to repository conventions.
-   Existing paragraph and chapter serialization remains unchanged.
-   Existing persistence behavior remains unchanged.

## Library Worker

Test the worker's initialization and shutdown with mocked
infrastructure.

Verify:

-   It initializes the database exactly once.
-   It initializes the correct storage adapter.
-   Local storage uses the existing `STORAGE_PATH` and default.
-   R2 storage uses `R2StorageAdapter.from_settings`.
-   It constructs only required repositories.
-   It starts exactly one extraction loop.
-   It passes the shutdown event.
-   It handles SIGINT/SIGTERM correctly.
-   It closes the database engine during shutdown.
-   It does not initialize Telegram, FakeBot, Redis, LLM, auth, or Core
    Worker bootstrap dependencies.

## Core Worker

Verify:

-   It no longer imports or schedules the content extraction loop.
-   All existing unrelated background tasks remain registered.
-   Existing startup and shutdown behavior is preserved.

## Regression

Run the relevant existing test suites and then the complete test suite
if practical.

Do not weaken, skip, or delete existing tests to make the refactor pass.

------------------------------------------------------------------------

# 10. Static and Runtime Validation

After implementation, run:

``` bash
git diff --check
```

Inspect:

``` bash
git diff --stat
git diff
```

Compile the modified Python modules:

``` bash
python -m compileall -q \
    entrypoints \
    infrastructure/jobs/content_extraction_job.py \
    infrastructure/adapters/sqlalchemy_reader_repo.py
```

Run the targeted tests first.

Then run the full test suite using the project's existing test
configuration.

Do not install new dependencies merely to make tests pass.

Check imports and dependency boundaries.

Verify that:

``` bash
python -c "import entrypoints.library_worker_main"
```

does not trigger Core Worker initialization or external service
connections.

Also verify that importing:

``` bash
python -c "import infrastructure.jobs.content_extraction_job"
```

does not eagerly import PyMuPDF.

Use mocks and import-isolation tests where appropriate.

Do not claim that a worker is operationally healthy based only on
successful module import.

If possible, test startup and graceful shutdown against the project's
existing test database and mocked storage.

Do not connect to production databases or delete production data.

------------------------------------------------------------------------

# 11. Strict Engineering Constraints

These constraints are mandatory:

1.  Do not rewrite the application bootstrap architecture.
2.  Do not modify unrelated modules.
3.  Do not change database schemas or migrations.
4.  Do not introduce a second database engine implementation.
5.  Do not install additional packages without a demonstrated need.
6.  Do not change the storage backend's semantics.
7.  Do not hardcode credentials or secrets.
8.  Do not expose environment secrets in logs or reports.
9.  Do not remove existing background jobs.
10. Do not introduce multiple extraction loops.
11. Do not claim tests passed unless they were actually executed.
12. Do not suppress database errors.
13. Do not silently convert invalid IDs to arbitrary values.
14. Preserve existing async and cancellation semantics.
15. Prefer minimal, reversible changes over broad refactoring.

------------------------------------------------------------------------

# 12. Execution Strategy

Work in the following phases.

### Phase 1 --- Investigation

Inspect all relevant source files, interfaces, tests, settings, and
deployment configuration.

Produce a concise report containing:

-   Current Core Worker dependency graph
-   Current extraction job dependency graph
-   Existing database initialization sequence
-   Existing storage initialization sequence
-   Existing worker shutdown behavior
-   Exact files that require modification
-   Potential regressions and risks
-   Proposed Library Worker initialization sequence

Do not modify files during this phase.

### Phase 2 --- Extraction and Repository Corrections

Implement:

-   Lazy PyMuPDF imports
-   Correct domain/ORM ID conversion
-   Database query exception propagation
-   Focused regression tests

Run targeted tests and inspect the diff.

Do not create the new worker until this phase passes.

### Phase 3 --- Library Worker Implementation

Create:

``` text
entrypoints/library_worker_main.py
```

Implement minimal database, storage, repository, signal, and shutdown
initialization.

Add worker isolation and lifecycle tests.

Run targeted tests.

### Phase 4 --- Core Worker Separation

Remove only content extraction scheduling and imports from the Core
Worker.

Run Core Worker regression tests.

Verify unrelated jobs remain unchanged.

### Phase 5 --- Deployment and Documentation

Update only the verified deployment configuration and relevant
documentation.

Document:

-   Core Worker command
-   Library Worker command
-   Required environment variables
-   Storage configuration
-   One-instance restriction
-   Startup and shutdown behavior

### Phase 6 --- Final Validation

Run all relevant tests.

Inspect the final diff.

Report all modified and created files.

Report all test commands and their actual results.

Report any tests that could not be executed and why.

List any remaining risks or deployment steps.

------------------------------------------------------------------------

# 13. Required Final Report

At completion, provide:

1.  Architecture before and after the refactor.
2.  List of modified files.
3.  List of newly created files.
4.  Explanation of each significant change.
5.  Confirmation that Core Worker no longer performs content extraction.
6.  Confirmation that Library Worker uses the existing database and
    storage infrastructure.
7.  Confirmation that both local and R2 storage paths are supported.
8.  Confirmation that the Library Worker does not initialize unrelated
    Core Worker dependencies.
9.  Test commands and actual pass/fail counts.
10. `git diff --check` result.
11. Known limitations, especially the single-Library-Worker deployment
    constraint.
12. Exact commands to start the Core Worker and Library Worker.

## Final Instruction

Prioritize correctness, architectural isolation, backward compatibility,
and operational safety over speed.

Do not assume that an implementation detail exists merely because it is
described here. Verify every constructor, signature, import path,
setting, and lifecycle function in the actual repository before using
it.

If an assumption is incorrect, adapt the implementation to the existing
codebase and explain the deviation.

Do not perform destructive operations.

Do not finish with an untested implementation.

The final result must be a minimal, well-tested separation of book
content extraction from the Core Worker, with no unintended changes to
the rest of Bayan.

------------------------------------------------------------------------

## Additional Review Guidance

Before approving the agent's work, pay particular attention to these
three conditions:

1.  **Verified initialization:** The new worker must use the existing
    database engine and repository infrastructure. It must not create
    parallel implementations.
2.  **Real test evidence:** A successful `compileall` is not sufficient.
    Extraction, repository, worker-isolation, lifecycle, and regression
    tests must pass.
3.  **Single-worker constraint:** Do not run more than one Library
    Worker until a safe mechanism exists to prevent duplicate processing
    of the same book.

Require the agent to complete each phase sequentially. It must not
proceed to the next phase if the current phase's tests fail. The agent
should provide its investigation report before making the first code
change.
