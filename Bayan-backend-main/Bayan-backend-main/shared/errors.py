"""Base exception classes for the entire application.

Hierarchy::

    ZamzamError (root)
    ├── DomainError          — business-rule violations
    │   ├── NotFoundError    — aggregate / entity not found
    │   ├── ConflictError    — uniqueness / state conflict
    │   └── ValidationError  — value-object invariant breach
    └── InfraError           — infrastructure / I-O failures
        ├── PersistenceError — database read/write errors
        ├── CacheError       — Redis / cache layer errors
        └── ExternalError    — third-party API / network errors

Design notes:
  - Every class carries a human-readable ``detail`` string and an
    optional machine-readable ``code`` for structured logging.
  - Zero external dependencies — stdlib only.
  - All classes are intentionally *not* frozen so that callers
    can enrich them before re-raising (e.g. attaching a user-id).
"""

from __future__ import annotations

from enum import Enum, auto
from typing import Any

__all__ = [
    "AccountPendingDeletionError",
    # Application Enums
    "AppError",
    "CacheError",
    "ConflictError",
    # Domain branch
    "DomainError",
    "ExternalError",
    "IdentityConflictError",
    # Infra branch
    "InfraError",
    "NotFoundError",
    "PersistenceError",
    "RateLimitError",
    "TenantError",
    "TokenExpiredError",
    "TokenInvalidError",
    # Auth exception classes
    "UnauthenticatedError",
    "ValidationError",
    "VerificationRequiredError",
    # Root
    "ZamzamError",
]


# ── Application Errors (Result Pattern) ───────────────────────


class AppError(Enum):
    """Standard error codes used in the Result[T, AppError] return type.

    Used across application ports (e.g., repositories, adapters).

    HISTORICAL NOTE
    ───────────────
    An earlier audit revealed that adapters referenced enum members
    (RATE_LIMITED, INVALID_ARGUMENT, PARSE_ERROR, EXTERNAL_ERROR,
    FILE_TOO_LARGE, NOT_FOUND) that were not defined here, causing
    AttributeError at runtime.  Those were added in a previous fix.

    PHASE 0 FIX (Critical C-6)
    ──────────────────────────
    Three more members were referenced but undefined, surfacing in
    Mypy --strict as `[attr-defined]` errors in:

      • application/admin/manage_users_use_case.py  (FORBIDDEN ×6)
      • infrastructure/adapters/local_storage_adapter.py
        (STORAGE_UNAVAILABLE, STORAGE_ERROR)

    They are introduced here so that Phases 7 and 10 can wire them
    without further edits to this file.
    """

    # ── Core domain errors ────────────────────────────────────
    NOT_FOUND = auto()  # aggregate / entity does not exist
    CONFLICT = auto()  # uniqueness or state constraint violated
    INVALID_INPUT = auto()  # caller-supplied data failed validation

    # ── Authorization (PHASE 0) ───────────────────────────────
    FORBIDDEN = auto()  # caller lacks the required permission /
    # role to perform this operation

    # ── Infrastructure / availability errors ──────────────────
    UNAVAILABLE = auto()  # upstream service / DB temporarily unreachable
    INTERNAL = auto()  # unexpected internal failure

    # ── Storage-specific (PHASE 0) ────────────────────────────
    STORAGE_UNAVAILABLE = auto()  # disk full, read-only FS, permission
    # denied — operationally distinct from
    # generic UNAVAILABLE because the user
    # cannot retry their way out
    STORAGE_ERROR = auto()  # generic file-system error not covered
    # by the more specific codes above

    # ── Auth / identity errors (BAYAN AUTH MIGRATION) ─────────
    UNAUTHENTICATED = auto()  # caller did not present valid credentials
    TOKEN_EXPIRED = auto()  # JWT / magic-link / link-token has expired
    TOKEN_INVALID = auto()  # JWT / magic-link / link-token is malformed or invalid
    IDENTITY_CONFLICT = auto()  # identity already linked to another account
    VERIFICATION_REQUIRED = auto()  # email / phone verification needed before action
    ACCOUNT_PENDING_DELETION = auto()  # account is in the 30-day grace period

    # ── External adapter errors ───────────────────────────────
    RATE_LIMITED = auto()  # HTTP 429 or Cloudflare challenge from upstream
    INVALID_ARGUMENT = auto()  # caller passed a structurally invalid argument
    # (e.g. empty MD5 to download_book)
    PARSE_ERROR = auto()  # upstream HTML/JSON could not be parsed
    EXTERNAL_ERROR = auto()  # upstream returned an unexpected HTTP 4xx
    FILE_TOO_LARGE = auto()  # downloaded file exceeds the configured size guard

    # ── SaaS quota enforcement (Phase 1, S4) ──────────────────────────
    QUOTA_EXCEEDED = auto()  # tenant has exceeded their tier's resource limit

    # ── Email verification (Phase 1, S5) ─────────────────────────────
    EMAIL_ALREADY_EXISTS = auto()  # email is already registered
    EMAIL_ALREADY_VERIFIED = auto()  # email is already verified
    VERIFICATION_CODE_INVALID = auto()  # wrong or expired verification code

    # ── Archive / bulk-upload errors (Phase 6/7) ──────────────────────
    UNSUPPORTED_ARCHIVE = auto()  # .rar / .7z / other unsupported archive format


# ── Root ──────────────────────────────────────────────────────


class ZamzamError(Exception):
    """Root exception for all application-specific errors.

    Parameters
    ----------
    detail:
        Human-readable description of what went wrong.
    code:
        Optional short machine-readable identifier, e.g.
        ``"book.not_found"`` — useful for structured logging and
        API error responses.
    context:
        Arbitrary extra data attached for debugging (never shown
        to end-users; logged at DEBUG level).

    """

    def __init__(
        self,
        detail: str,
        *,
        code: str | None = None,
        context: dict[str, Any] | None = None,
    ) -> None:
        """Initialise with a human-readable *detail*, optional *code*, and optional *context*."""
        super().__init__(detail)
        self.detail: str = detail
        self.code: str | None = code
        self.context: dict[str, Any] = context or {}

    def __repr__(self) -> str:
        """Return a string representation with detail, code, and context."""
        parts = [f"detail={self.detail!r}"]
        if self.code:
            parts.append(f"code={self.code!r}")
        if self.context:
            parts.append(f"context={self.context!r}")
        return f"{type(self).__name__}({', '.join(parts)})"


# ── Domain branch ─────────────────────────────────────────────


class DomainError(ZamzamError):
    """Base for all domain / business-rule violations.

    Raised inside the *domain* and *application* layers.
    Should never wrap lower-level I/O exceptions — use
    :class:`InfraError` for those.
    """


class NotFoundError(DomainError):
    """Raised when a requested aggregate or entity does not exist.

    Example::

        raise NotFoundError("Book not found", code="book.not_found",
                            context={"book_id": 42})
    """

    def __init__(
        self,
        detail: str,
        *,
        code: str = "not_found",
        context: dict[str, Any] | None = None,
    ) -> None:
        """Initialise with *detail*, optional *code* (default ``not_found``), and optional *context*."""
        super().__init__(detail, code=code, context=context)


class ConflictError(DomainError):
    """Raised when an operation would violate a uniqueness or state constraint.

    Example::

        raise ConflictError("A book with this ISBN already exists",
                            code="book.duplicate_isbn")
    """

    def __init__(
        self,
        detail: str,
        *,
        code: str = "conflict",
        context: dict[str, Any] | None = None,
    ) -> None:
        """Initialise with *detail*, optional *code* (default ``conflict``), and optional *context*."""
        super().__init__(detail, code=code, context=context)


class ValidationError(DomainError):
    """Raised when a value-object or command DTO fails an invariant check.

    Example::

        raise ValidationError("Title must not be empty",
                              code="book.invalid_title",
                              context={"field": "title"})
    """

    def __init__(
        self,
        detail: str,
        *,
        code: str = "validation_error",
        context: dict[str, Any] | None = None,
    ) -> None:
        """Initialise with *detail*, optional *code* (default ``validation_error``), and optional *context*."""
        super().__init__(detail, code=code, context=context)


# ── Infra branch ──────────────────────────────────────────────


class InfraError(ZamzamError):
    """Base for all infrastructure / I-O failures.

    Always wraps the original low-level exception via the standard
    ``raise InfraError(...) from original`` pattern so that the full
    cause chain is preserved in tracebacks.
    """


class PersistenceError(InfraError):
    """Raised when a database read or write operation fails.

    Example::

        try:
            await session.commit()
        except SQLAlchemyError as exc:
            raise PersistenceError("Failed to save book",
                                   code="db.write_failed",
                                   context={"table": "books"}) from exc
    """

    def __init__(
        self,
        detail: str,
        *,
        code: str = "db.error",
        context: dict[str, Any] | None = None,
    ) -> None:
        """Initialise with *detail*, optional *code* (default ``db.error``), and optional *context*."""
        super().__init__(detail, code=code, context=context)


class CacheError(InfraError):
    """Raised when a Redis or in-memory cache operation fails.

    Example::

        raise CacheError("Redis connection refused",
                         code="cache.unavailable")
    """

    def __init__(
        self,
        detail: str,
        *,
        code: str = "cache.error",
        context: dict[str, Any] | None = None,
    ) -> None:
        """Initialise with *detail*, optional *code* (default ``cache.error``), and optional *context*."""
        super().__init__(detail, code=code, context=context)


class ExternalError(InfraError):
    """Raised when a call to a third-party API or external network resource fails.

    Example::

        raise ExternalError("Groq API returned 503",
                            code="groq.unavailable",
                            context={"status_code": 503})
    """

    def __init__(
        self,
        detail: str,
        *,
        code: str = "external.error",
        context: dict[str, Any] | None = None,
    ) -> None:
        """Initialise with *detail*, optional *code* (default ``external.error``), and optional *context*."""
        super().__init__(detail, code=code, context=context)


# ══════════════════════════════════════════════════════════════════════════════
# Auth exception classes  (BAYAN AUTH MIGRATION)
# ══════════════════════════════════════════════════════════════════════════════


class UnauthenticatedError(DomainError):
    """Raised when a caller has not presented valid credentials.

    Example::

        raise UnauthenticatedError("Missing or invalid Authorization header",
                                    code="auth.unauthenticated")
    """

    def __init__(
        self,
        detail: str,
        *,
        code: str = "auth.unauthenticated",
        context: dict[str, Any] | None = None,
    ) -> None:
        """Initialise with *detail*, optional *code*, and optional *context*."""
        super().__init__(detail, code=code, context=context)


class TokenExpiredError(DomainError):
    """Raised when a JWT, magic-link, or link-token has expired.

    Example::

        raise TokenExpiredError("Magic link has expired",
                                 code="auth.token_expired")
    """

    def __init__(
        self,
        detail: str,
        *,
        code: str = "auth.token_expired",
        context: dict[str, Any] | None = None,
    ) -> None:
        """Initialise with *detail*, optional *code*, and optional *context*."""
        super().__init__(detail, code=code, context=context)


class TokenInvalidError(DomainError):
    """Raised when a JWT, magic-link, or link-token is malformed or invalid.

    Example::

        raise TokenInvalidError("Invalid JWT signature",
                                 code="auth.token_invalid")
    """

    def __init__(
        self,
        detail: str,
        *,
        code: str = "auth.token_invalid",
        context: dict[str, Any] | None = None,
    ) -> None:
        """Initialise with *detail*, optional *code*, and optional *context*."""
        super().__init__(detail, code=code, context=context)


class IdentityConflictError(DomainError):
    """Raised when an identity is already linked to another account.

    Example::

        raise IdentityConflictError(
            "This Telegram account is already linked to another user",
            code="auth.identity_conflict",
        )
    """

    def __init__(
        self,
        detail: str,
        *,
        code: str = "auth.identity_conflict",
        context: dict[str, Any] | None = None,
    ) -> None:
        """Initialise with *detail*, optional *code*, and optional *context*."""
        super().__init__(detail, code=code, context=context)


class VerificationRequiredError(DomainError):
    """Raised when email/phone verification is needed before an action.

    Example::

        raise VerificationRequiredError(
            "Please verify your email before merging accounts",
            code="auth.verification_required",
        )
    """

    def __init__(
        self,
        detail: str,
        *,
        code: str = "auth.verification_required",
        context: dict[str, Any] | None = None,
    ) -> None:
        """Initialise with *detail*, optional *code*, and optional *context*."""
        super().__init__(detail, code=code, context=context)


class AccountPendingDeletionError(DomainError):
    """Raised when an account is in the 30-day grace period.

    Example::

        raise AccountPendingDeletionError(
            "This account is scheduled for deletion. Log in to restore it.",
            code="auth.account_pending_deletion",
        )
    """

    def __init__(
        self,
        detail: str,
        *,
        code: str = "auth.account_pending_deletion",
        context: dict[str, Any] | None = None,
    ) -> None:
        """Initialise with *detail*, optional *code*, and optional *context*."""
        super().__init__(detail, code=code, context=context)


# ── Rate limiting / Tenant errors ───────────────────────────────


class RateLimitError(InfraError):
    """Raised when a rate limit is exceeded (HTTP 429 / quota enforcement).

    Example::

        raise RateLimitError("Too many requests", code="ratelimit.exceeded")
    """

    def __init__(
        self,
        detail: str,
        *,
        code: str = "ratelimit.exceeded",
        context: dict[str, Any] | None = None,
    ) -> None:
        """Initialise with *detail*, optional *code*, and optional *context*."""
        super().__init__(detail, code=code, context=context)


class TenantError(DomainError):
    """Raised when a tenant-related operation fails.

    Example::

        raise TenantError("Tenant not found", code="tenant.not_found")
    """

    def __init__(
        self,
        detail: str,
        *,
        code: str = "tenant.error",
        context: dict[str, Any] | None = None,
    ) -> None:
        """Initialise with *detail*, optional *code*, and optional *context*."""
        super().__init__(detail, code=code, context=context)


class TenantNotAllowedError(TenantError):
    """Raised when a tenant resolves outside the configured schema allowlist.

    P1-4: the schema allowlist is config-driven and **default-deny** — a request
    whose tenant resolves to a schema not present in ``TENANT_SCHEMA_ALLOWLIST``
    must be rejected at both the request boundary and the DB access layer
    (fail-closed) rather than silently falling back to the shared ``public``
    schema.
    """

    def __init__(
        self,
        detail: str,
        *,
        schema_name: str | None = None,
        tenant_id: str | None = None,
        allowed: list[str] | None = None,
    ) -> None:
        context: dict[str, Any] = {}
        if schema_name is not None:
            context["schema_name"] = schema_name
        if tenant_id is not None:
            context["tenant_id"] = tenant_id
        if allowed is not None:
            context["allowed"] = allowed
        super().__init__(detail, code="tenant.not_allowed", context=context)
