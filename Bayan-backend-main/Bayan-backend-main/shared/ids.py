"""Strong-typed identifier wrappers.

Why NewType instead of a class?
────────────────────────────────
• Zero runtime overhead — at runtime these are identity functions; the
  wrapper disappears entirely.
• mypy / pyright treat them as distinct types, so passing a raw ``int``
  where a ``BookId`` is expected is a type error.
• No accidental cross-domain ID collisions:
    book_repo.get(user_id)   ← caught by the type checker
    book_repo.get(book_id)   ← OK

Constructor helpers (mk_*) centralise the cast so that raw values from I/O
boundaries (DB rows, API payloads) are upgraded to strong IDs in exactly one
place.

BAYAN AUTH MIGRATION
────────────────────
UserId is now the CENTRAL account identifier — NOT telegram_id.  All use cases
interact exclusively with UserId.  Provider-specific identifiers (TelegramId,
GoogleSub) live ONLY in the auth layer and must never leak into domain/use-case
code.

The golden rule: domain/application layers speak UserId; only auth adapters
touch TelegramId / GoogleSub / Email.
"""

from __future__ import annotations

import uuid
from typing import NewType

__all__ = [
    "AuthorId",
    "BookId",
    "CategoryId",
    "ConversationId",
    "GoogleSub",
    "IdentityId",
    "LoginEventId",
    "PermissionId",
    "QueueId",
    "RequestId",
    "RoleId",
    "SessionId",
    "TelegramId",
    "TenantId",
    "UserId",
    "mk_author_id",
    "mk_book_id",
    "mk_category_id",
    "mk_conversation_id",
    "mk_identity_id",
    "mk_login_event_id",
    "mk_permission_id",
    "mk_queue_id",
    "mk_recovery_code_id",
    "mk_request_id",
    "mk_role_id",
    "mk_session_id",
    "mk_tenant_id",
    "mk_totp_id",
    "mk_user_id",
]

# ══════════════════════════════════════════════════════════════════════════════
# Core domain ID types
# ══════════════════════════════════════════════════════════════════════════════

BookId = NewType("BookId", int)
"""
Identifies a single :class:`domain.book.Book` aggregate.
Backed by the ``books.id`` auto-increment primary key.
"""

AuthorId = NewType("AuthorId", int)
"""
Identifies a single :class:`domain.author.Author` aggregate.
Backed by the ``authors.id`` auto-increment primary key.
"""

CategoryId = NewType("CategoryId", int)
"""
Identifies a single :class:`domain.category.Category`.
Backed by the ``categories.id`` auto-increment primary key.
"""

UserId = NewType("UserId", str)
"""
CENTRAL account identifier (UUID-4 hex string).
All use cases and domain code interact exclusively with this type.
Provider-specific IDs (TelegramId, GoogleSub) are resolved to UserId
by the auth layer and must never appear in use case / domain code.
"""

RequestId = NewType("RequestId", str)
"""
Identifies a single :class:`domain.request.BookRequest` aggregate.
Stored as a UUID-4 hex string to avoid integer enumeration.
"""

QueueId = NewType("QueueId", str)
"""
Identifies a background-task queue slot in Redis or a task broker.
Stored as a UUID-4 hex string.
"""

TenantId = NewType("TenantId", str)
"""
Identifies a single tenant organisation in the multi-tenant system.
Stored as a UUID-4 hex string.
"""

# ══════════════════════════════════════════════════════════════════════════════
# Auth / identity ID types  (BAYAN AUTH MIGRATION)
# ══════════════════════════════════════════════════════════════════════════════

SessionId = NewType("SessionId", str)
"""
Identifies a single user session.
Stored as a UUID-4 hex string.
"""

RoleId = NewType("RoleId", int)
"""
Identifies an RBAC role.
Backed by the ``roles.id`` auto-increment primary key.
"""

PermissionId = NewType("PermissionId", int)
"""
Identifies an RBAC permission.
Backed by the ``permissions.id`` auto-increment primary key.
"""

IdentityId = NewType("IdentityId", str)
"""
Identifies a linked identity record.
Stored as a UUID-4 hex string.
"""

LoginEventId = NewType("LoginEventId", str)
"""
Identifies a single login audit event.
Stored as a UUID-4 hex string.
"""

TotpId = NewType("TotpId", str)
"""
Identifies a user's TOTP 2FA record.
Stored as the UserId (one-to-one with user_accounts).
"""

RecoveryCodeId = NewType("RecoveryCodeId", str)
"""
Identifies a single 2FA recovery code.
Stored as a UUID-4 hex string.
"""

ConversationId = NewType("ConversationId", str)
"""
Identifies a single chat conversation.
Stored as a UUID-4 hex string.
"""

# ══════════════════════════════════════════════════════════════════════════════
# Provider-specific IDs  (auth layer ONLY — never in domain/use cases)
# ══════════════════════════════════════════════════════════════════════════════

TelegramId = NewType("TelegramId", int)
"""
Telegram user-id (``telegram_id``).
Used STRICTLY inside auth adapters; never in domain entities or use cases.
"""

GoogleSub = NewType("GoogleSub", str)
"""
Google OAuth ``sub`` claim.
Used STRICTLY inside auth adapters; never in domain entities or use cases.
"""


# ── Constructor helpers ────────────────────────────────────────────────────────


def mk_book_id(value: int) -> BookId:
    """Upgrade a raw ``int`` to a :class:`BookId`.

    Raises
    ------
    TypeError
        If *value* is not an int.
    ValueError
        If *value* is not a positive integer.

    """
    if not isinstance(value, int) or isinstance(value, bool):
        raise TypeError(f"BookId must be an int, got {type(value).__name__!r}")
    if value <= 0:
        raise ValueError(f"BookId must be a positive integer, got {value}")
    return BookId(value)


def mk_author_id(value: int) -> AuthorId:
    """Upgrade a raw ``int`` to a :class:`AuthorId`.

    Raises
    ------
    TypeError
        If *value* is not an int.
    ValueError
        If *value* is not a positive integer.

    """
    if not isinstance(value, int) or isinstance(value, bool):
        raise TypeError(f"AuthorId must be an int, got {type(value).__name__!r}")
    if value <= 0:
        raise ValueError(f"AuthorId must be a positive integer, got {value}")
    return AuthorId(value)


def mk_category_id(value: int) -> CategoryId:
    if not isinstance(value, int) or isinstance(value, bool):
        raise TypeError(f"CategoryId must be an int, got {type(value).__name__!r}")
    if value <= 0:
        raise ValueError(f"CategoryId must be a positive integer, got {value}")
    return CategoryId(value)


def mk_user_id(value: str | None = None) -> UserId:
    """Upgrade a raw ``str`` to a :class:`UserId`, or generate a fresh UUID-4.

    Parameters
    ----------
    value:
        An existing UUID-4 hex string (with or without hyphens).
        If ``None``, a new UUID-4 is generated.

    Raises
    ------
    ValueError
        If *value* is provided but is not a valid UUID string.

    """
    if value is None:
        return UserId(uuid.uuid4().hex)
    try:
        normalised = uuid.UUID(value).hex
    except (ValueError, AttributeError) as exc:
        raise ValueError(f"UserId must be a valid UUID string, got {value!r}") from exc
    return UserId(normalised)


def mk_request_id(value: str | None = None) -> RequestId:
    """Upgrade a raw ``str`` to a :class:`RequestId`, or generate a fresh UUID-4.

    Parameters
    ----------
    value:
        An existing UUID-4 hex string (with or without hyphens).
        If ``None``, a new UUID-4 is generated.

    Raises
    ------
    ValueError
        If *value* is provided but is not a valid UUID string.

    """
    if value is None:
        return RequestId(uuid.uuid4().hex)
    try:
        normalised = uuid.UUID(value).hex
    except (ValueError, AttributeError) as exc:
        raise ValueError(f"RequestId must be a valid UUID string, got {value!r}") from exc
    return RequestId(normalised)


def mk_queue_id(value: str | None = None) -> QueueId:
    """Upgrade a raw ``str`` to a :class:`QueueId`, or generate a fresh UUID-4.

    Parameters
    ----------
    value:
        An existing UUID-4 hex string (with or without hyphens).
        If ``None``, a new UUID-4 is generated.

    Raises
    ------
    ValueError
        If *value* is provided but is not a valid UUID string.

    """
    if value is None:
        return QueueId(uuid.uuid4().hex)
    try:
        normalised = uuid.UUID(value).hex
    except (ValueError, AttributeError) as exc:
        raise ValueError(f"QueueId must be a valid UUID string, got {value!r}") from exc
    return QueueId(normalised)


def mk_tenant_id(value: str | None = None) -> TenantId:
    """Upgrade a raw ``str`` to a :class:`TenantId`, or generate a fresh UUID-4.

    Parameters
    ----------
    value:
        An existing UUID-4 hex string (with or without hyphens).
        If ``None``, a new UUID-4 is generated.

    Raises
    ------
    ValueError
        If *value* is provided but is not a valid UUID string.

    """
    if value is None:
        return TenantId(uuid.uuid4().hex)
    try:
        normalised = uuid.UUID(value).hex
    except (ValueError, AttributeError) as exc:
        raise ValueError(f"TenantId must be a valid UUID string, got {value!r}") from exc
    return TenantId(normalised)


# ══════════════════════════════════════════════════════════════════════════════
# Auth ID constructor helpers  (BAYAN AUTH MIGRATION)
# ══════════════════════════════════════════════════════════════════════════════


def mk_session_id(value: str | None = None) -> SessionId:
    """Upgrade a raw ``str`` to a :class:`SessionId`, or generate a fresh UUID-4.

    Parameters
    ----------
    value:
        An existing UUID-4 hex string (with or without hyphens).
        If ``None``, a new UUID-4 is generated.

    Raises
    ------
    ValueError
        If *value* is provided but is not a valid UUID string.

    """
    if value is None:
        return SessionId(uuid.uuid4().hex)
    try:
        normalised = uuid.UUID(value).hex
    except (ValueError, AttributeError) as exc:
        raise ValueError(f"SessionId must be a valid UUID string, got {value!r}") from exc
    return SessionId(normalised)


def mk_role_id(value: int) -> RoleId:
    """Upgrade a raw ``int`` to a :class:`RoleId`.

    Raises
    ------
    TypeError
        If *value* is not an int.
    ValueError
        If *value* is not a positive integer.

    """
    if not isinstance(value, int) or isinstance(value, bool):
        raise TypeError(f"RoleId must be an int, got {type(value).__name__!r}")
    if value <= 0:
        raise ValueError(f"RoleId must be a positive integer, got {value}")
    return RoleId(value)


def mk_permission_id(value: int) -> PermissionId:
    """Upgrade a raw ``int`` to a :class:`PermissionId`.

    Raises
    ------
    TypeError
        If *value* is not an int.
    ValueError
        If *value* is not a positive integer.

    """
    if not isinstance(value, int) or isinstance(value, bool):
        raise TypeError(f"PermissionId must be an int, got {type(value).__name__!r}")
    if value <= 0:
        raise ValueError(f"PermissionId must be a positive integer, got {value}")
    return PermissionId(value)


def mk_identity_id(value: str | None = None) -> IdentityId:
    """Upgrade a raw ``str`` to a :class:`IdentityId`, or generate a fresh UUID-4.

    Parameters
    ----------
    value:
        An existing UUID-4 hex string (with or without hyphens).
        If ``None``, a new UUID-4 is generated.

    Raises
    ------
    ValueError
        If *value* is provided but is not a valid UUID string.

    """
    if value is None:
        return IdentityId(uuid.uuid4().hex)
    try:
        normalised = uuid.UUID(value).hex
    except (ValueError, AttributeError) as exc:
        raise ValueError(f"IdentityId must be a valid UUID string, got {value!r}") from exc
    return IdentityId(normalised)


def mk_login_event_id(value: str | None = None) -> LoginEventId:
    """Upgrade a raw ``str`` to a :class:`LoginEventId`, or generate a fresh UUID-4.

    Parameters
    ----------
    value:
        An existing UUID-4 hex string (with or without hyphens).
        If ``None``, a new UUID-4 is generated.

    Raises
    ------
    ValueError
        If *value* is provided but is not a valid UUID string.

    """
    if value is None:
        return LoginEventId(uuid.uuid4().hex)
    try:
        normalised = uuid.UUID(value).hex
    except (ValueError, AttributeError) as exc:
        raise ValueError(f"LoginEventId must be a valid UUID string, got {value!r}") from exc
    return LoginEventId(normalised)


def mk_totp_id(value: str | None = None) -> TotpId:
    """Upgrade a raw ``str`` to a :class:`TotpId`, or generate a fresh UUID-4."""
    if value is None:
        return TotpId(uuid.uuid4().hex)
    try:
        normalised = uuid.UUID(value).hex
    except (ValueError, AttributeError) as exc:
        raise ValueError(f"TotpId must be a valid UUID string, got {value!r}") from exc
    return TotpId(normalised)


def mk_recovery_code_id(value: str | None = None) -> RecoveryCodeId:
    """Upgrade a raw ``str`` to a :class:`RecoveryCodeId`, or generate a fresh UUID-4."""
    if value is None:
        return RecoveryCodeId(uuid.uuid4().hex)
    try:
        normalised = uuid.UUID(value).hex
    except (ValueError, AttributeError) as exc:
        raise ValueError(f"RecoveryCodeId must be a valid UUID string, got {value!r}") from exc
    return RecoveryCodeId(normalised)


def mk_conversation_id(value: str | None = None) -> ConversationId:
    """Upgrade a raw ``str`` to a :class:`ConversationId`, or generate a fresh UUID-4."""
    if value is None:
        return ConversationId(uuid.uuid4().hex)
    try:
        normalised = uuid.UUID(value).hex
    except (ValueError, AttributeError) as exc:
        raise ValueError(f"ConversationId must be a valid UUID string, got {value!r}") from exc
    return ConversationId(normalised)
