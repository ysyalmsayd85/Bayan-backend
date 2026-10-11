"""Use-case decorators for cross-cutting concerns.

SaaS Transformation — Phase 1, S4 (Tier Enforcement & Quota Checks)

``@enforce_quota``
    Wraps a use-case ``__call__`` method so that it checks the current
    tenant's quota *before* running the business logic.  Requires the
    use-case to carry a ``quota_port`` attribute (injected via ``__init__``).

    Usage::

        @enforce_quota("books_stored", "max_books")
        class UploadBookUseCase:
            def __init__(self, ..., quota_port: QuotaPort):
                self.quota_port = quota_port
            ...
"""

from __future__ import annotations

import contextlib
import functools
import logging
from collections.abc import Callable
from typing import Any, TypeVar, cast

from application.ports.external.cache_port import CachePort
from application.ports.repositories.tenant_repo import TenantRepo
from domain.value_objects.tenant_tier import TenantTier
from shared.constants import DEFAULT_TENANT_ID
from shared.errors import AppError
from shared.result import Err, Ok
from shared.tenant_context import TenantContext

logger = logging.getLogger(__name__)

_F = TypeVar("_F", bound=Callable[..., Any])

# Default tenant UUID (all-zeros) — used for anonymous/unauthenticated requests.
# Quota enforcement is skipped for this tenant since it represents the public
# tier where per-tenant quotas are not meaningful.
_DEFAULT_TENANT_HEX: str = str(DEFAULT_TENANT_ID)

# Distributed cache for tenant tier lookups (set during bootstrap).
# Shared across all Uvicorn workers via Redis so every worker sees the same
# cached tenant tier and avoids redundant DB round-trips.
_cache_port: CachePort | None = None
_TENANT_CACHE_TTL: int = 60


def set_cache_port(cp: CachePort | None) -> None:
    global _cache_port
    _cache_port = cp


def set_tenant_cache_ttl(ttl_seconds: int) -> None:
    global _TENANT_CACHE_TTL
    if ttl_seconds <= 0:
        raise ValueError("tenant cache TTL must be > 0")
    _TENANT_CACHE_TTL = ttl_seconds


def _resolve_call(use_case_class: type) -> Callable[..., Any] | None:
    """Return the class's own/inherited ``__call__`` implementation.

    A plain ``getattr(cls, "__call__", None)`` is useless here: attribute
    lookup on a *class object* consults the metaclass, so it always finds
    ``type.__call__`` (the instance-construction slot wrapper) instead of
    ``None``.  Walking ``__mro__`` ``vars()`` finds a true user-defined
    ``__call__`` (or returns ``None`` when the class is not callable).
    """
    for klass in use_case_class.__mro__:
        method = vars(klass).get("__call__")
        if method is not None:
            return cast(Callable[..., Any], method)
    return None


def enforce_quota(metric: str, limit_attr: str) -> Callable[[type], type]:
    """Decorator: check tenant quota before a use-case executes.

    Parameters
    ----------
    metric:
        The resource being consumed (e.g. ``"books_stored"``).
    limit_attr:
        The ``TenantTier`` property that defines the limit
        (e.g. ``"max_books"``).
    """

    def decorator(use_case_class: type) -> type:
        original_execute = _resolve_call(use_case_class)
        if original_execute is None:
            raise TypeError(f"{use_case_class.__name__} has no '__call__' method — cannot apply @enforce_quota")

        @functools.wraps(original_execute)
        async def wrapper(self: Any, input_dto: Any, **kwargs: Any) -> Any:
            tenant_id = TenantContext.get()
            if tenant_id is None:
                logger.warning(
                    "[enforce_quota] No tenant context — skipping quota check for %s.%s",
                    type(self).__name__,
                    metric,
                )
                return await original_execute(self, input_dto, **kwargs)

            # Skip quota for the default (anonymous/public) tenant to avoid
            # unnecessary DB + Redis round-trips for unauthenticated requests.
            if tenant_id == _DEFAULT_TENANT_HEX:
                return await original_execute(self, input_dto, **kwargs)

            quota_port = getattr(self, "_quota_port", None) or getattr(self, "quota_port", None)
            if quota_port is None:
                logger.warning(
                    "[enforce_quota] quota_port not found on %s — skipping quota check",
                    type(self).__name__,
                )
                return await original_execute(self, input_dto, **kwargs)

            # Fail-closed tier resolution (S4e): if we cannot confirm the
            # tenant's tier (cache miss, invalid cached value, or a DB
            # failure) we default to the MOST RESTRICTIVE tier (FREE) rather
            # than granting PRO limits.  A confirmed tier is cached to avoid
            # repeat DB round-trips.
            tier: TenantTier = TenantTier.FREE
            tier_confirmed: bool = False
            key = f"tenant_tier:{tenant_id}"
            if _cache_port is not None:
                cached_res = await _cache_port.get(key)
                if isinstance(cached_res, Ok) and cached_res.unwrap() is not None:
                    with contextlib.suppress(ValueError):
                        candidate = TenantTier(cached_res.unwrap())
                        tier = candidate
                        tier_confirmed = True
            if not tier_confirmed:
                tenant_repo: TenantRepo | None = getattr(self, "_tenant_repo", None) or getattr(
                    self, "tenant_repo", None
                )
                if tenant_repo is not None:
                    tenant_result = await tenant_repo.get_by_id(tenant_id)
                    if isinstance(tenant_result, Ok):
                        tenant = tenant_result.unwrap()
                        if tenant is not None:
                            tier = tenant.tier
                            tier_confirmed = True
                            if _cache_port is not None:
                                await _cache_port.set(key, tier.value, _TENANT_CACHE_TTL)
                        else:
                            logger.warning(
                                "[enforce_quota] Tenant %s not found — fail-closed to %s",
                                tenant_id,
                                tier,
                            )
                    else:
                        logger.warning(
                            "[enforce_quota] Could not fetch tenant %s — fail-closed to %s",
                            tenant_id,
                            tier,
                        )
                else:
                    logger.warning(
                        "[enforce_quota] No tenant_repo on %s — fail-closed to %s",
                        type(self).__name__,
                        tier,
                    )

            check = await quota_port.check_quota(tenant_id, tier, metric, limit_attr)
            if isinstance(check, Ok) and not check.unwrap():
                logger.info(
                    "[enforce_quota] Quota exceeded for tenant=%s metric=%s limit_attr=%s tier=%s",
                    tenant_id,
                    metric,
                    limit_attr,
                    tier,
                )
                return Err(AppError.QUOTA_EXCEEDED)

            return await original_execute(self, input_dto, **kwargs)

        # setattr instead of ``use_case_class.__call__ = wrapper``: the latter
        # trips mypy's "method-assign" error since ``__call__`` is a special
        # method.  Runtime monkey-patching is the point of this decorator.
        setattr(use_case_class, "__call__", wrapper)  # noqa: B010
        return use_case_class

    return decorator
