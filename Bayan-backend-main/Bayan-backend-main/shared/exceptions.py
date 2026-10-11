"""shared/exceptions.py.

Convenience re-export of application exception types.

The canonical definitions live in :mod:`shared.errors`.  This module
exists so that other modules can write::

    from shared.exceptions import (
        DatabaseError,
        ExternalServiceError,
        ValidationError,
        AuthenticationError,
        RateLimitError,
        TenantError,
    )

All names are aliases for the canonical types in ``shared.errors``.
"""

from shared.errors import (
    CacheError as CacheError,
)
from shared.errors import (
    ConflictError as ConflictError,
)
from shared.errors import (
    ExternalError as ExternalServiceError,
)
from shared.errors import (
    NotFoundError as NotFoundError,
)
from shared.errors import (
    PersistenceError as DatabaseError,
)
from shared.errors import (
    RateLimitError as RateLimitError,
)
from shared.errors import (
    TenantError as TenantError,
)
from shared.errors import (
    TokenExpiredError as TokenExpiredError,
)
from shared.errors import (
    TokenInvalidError as TokenInvalidError,
)
from shared.errors import (
    UnauthenticatedError as AuthenticationError,
)
from shared.errors import (
    ValidationError as ValidationError,
)
from shared.errors import (
    ZamzamError as BayanException,
)

__all__ = [
    "AuthenticationError",
    "BayanException",
    "CacheError",
    "ConflictError",
    "DatabaseError",
    "ExternalServiceError",
    "NotFoundError",
    "RateLimitError",
    "TenantError",
    "TokenExpiredError",
    "TokenInvalidError",
    "ValidationError",
]
