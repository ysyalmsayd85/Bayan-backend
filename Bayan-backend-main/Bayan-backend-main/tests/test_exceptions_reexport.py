"""Tests for shared/exceptions.py — re-export aliases."""

from shared.exceptions import (
    AuthenticationError,
    BayanException,
    CacheError,
    ConflictError,
    DatabaseError,
    ExternalServiceError,
    NotFoundError,
    RateLimitError,
    TenantError,
    TokenExpiredError,
    TokenInvalidError,
    ValidationError,
)


class TestReExports:
    def test_all_aliases_are_importable(self) -> None:
        assert BayanException is not None
        assert AuthenticationError is not None
        assert CacheError is not None
        assert ConflictError is not None
        assert DatabaseError is not None
        assert ExternalServiceError is not None
        assert NotFoundError is not None
        assert RateLimitError is not None
        assert TenantError is not None
        assert TokenExpiredError is not None
        assert TokenInvalidError is not None
        assert ValidationError is not None

    def test_authentication_error_is_reexport(self) -> None:
        from shared.errors import UnauthenticatedError

        assert AuthenticationError is UnauthenticatedError

    def test_database_error_is_reexport(self) -> None:
        from shared.errors import PersistenceError

        assert DatabaseError is PersistenceError

    def test_external_service_error_is_reexport(self) -> None:
        from shared.errors import ExternalError

        assert ExternalServiceError is ExternalError

    def test_bayan_exception_is_reexport(self) -> None:
        from shared.errors import ZamzamError

        assert BayanException is ZamzamError

    def test_validation_error_is_reexport(self) -> None:
        from shared.errors import ValidationError as CoreValidationError

        assert ValidationError is CoreValidationError

    def test_all_names_in_all(self) -> None:
        from shared.exceptions import __all__

        assert "AuthenticationError" in __all__
        assert "ValidationError" in __all__
        assert "NotFoundError" in __all__
