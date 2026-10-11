"""infrastructure/di_container.py — punq-backed DI container with scope support.

Provides a thin wrapper around punq.Container with typed registration,
resolution, and scope management (Singleton / Scoped / Transient).
"""

from __future__ import annotations

from typing import Any, TypeVar, cast

import punq

_T = TypeVar("_T")


class DiContainer:
    """Wrapper around punq.Container with scope support.

    Usage
        container = DiContainer()
        container.register(BookRepo, instance=SqlalchemyBookRepo(...))   # singleton
        container.register(SearchBooksUseCase).as_singleton()            # auto-wired singleton
        container.register(SomeTransientService).as_transient()          # new per resolution

        scope = container.create_scope()
        scope.register(TenantContext, instance=TenantContext(tenant_id))
    """

    def __init__(self) -> None:
        self._container: punq.Container = punq.Container()

    def register(self, type_: type[Any], instance: object = None) -> punq.RegistrationBuilder:
        """Register *type_* in the container.

        If *instance* is given, it is returned on every resolution (singleton).
        Otherwise returns a ``RegistrationBuilder`` for chaining ``.as_singleton()``
        (default) or ``.as_transient()``.
        """
        if instance is not None:
            return self._container.register(type_, instance=instance)
        return self._container.register(type_)

    def register_instance(self, type_: type[Any], instance: object) -> None:
        """Convenience: register a pre-built singleton instance."""
        self._container.register(type_, instance=instance)

    def register_singleton(self, type_: type[Any]) -> None:
        """Convenience: register *type_* as auto-wired singleton."""
        self._container.register(type_).as_singleton()

    def resolve(self, type_: type[_T]) -> _T:
        """Resolve *type_* from the punq container."""
        return cast(_T, self._container.resolve(type_))

    def create_scope(self) -> punq.Container:
        """Create a child scope for per-request dependencies (e.g. TenantContext)."""
        return self._container.create_scope()

    def __contains__(self, type_: type[Any]) -> bool:
        """Check if *type_* is registered (best-effort via try/resolve)."""
        try:
            self._container.resolve(type_)
            return True
        except Exception:
            return False
