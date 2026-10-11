"""SQLAlchemy adapter for AuditRepo port.

SAAS TRANSFORMATION — Phase 1, S8 / Phase 3, S12
─────────────────────────────────────────────────
Replaces ``PostgresAuditRepo``.  Uses ORM models from ``orm_models``
for append-only audit logging against the ``admin_audit_log`` table.

S12 — HMAC‑signed audit entries
───────────────────────────────
Every audit log entry is signed with HMAC‑SHA256 using the configured
``AUDIT_HMAC_KEY``.  The signature covers ``{event_id}|{action}|{actor_id}|{timestamp}``
so that tampering with any of these fields invalidates the signature.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from application.ports.repositories.audit_repo import AuditRepo
from domain.entities.audit_event import AuditEvent
from infrastructure.database.orm_models import AdminAuditLogModel
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext
from shared.time_utils import ensure_utc, utc_now

logger = logging.getLogger(__name__)

_MAX_RECENT_LIMIT: int = 1_000


def _compute_hmac(key: str, event_id: str, action: str, actor_id: str, timestamp_iso: str) -> str:
    signing_key = key.encode("utf-8")
    message = f"{event_id}|{action}|{actor_id}|{timestamp_iso}".encode()
    return hmac.new(signing_key, message, hashlib.sha256).hexdigest()


def _encode_metadata(metadata: dict[str, Any]) -> str:
    try:
        return json.dumps(metadata, ensure_ascii=False, separators=(",", ":"), default=str)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"AuditEvent.metadata is not JSON-encodable: {exc}") from exc


def _verify_hmac(key: str, event: AuditEvent) -> bool:
    """Verify the HMAC-SHA256 signature of an audit event.

    Returns ``True`` when the signature is valid or no HMAC key is configured.
    Returns ``False`` when the signature is missing or does not match.

    SECURITY (H-002): This is called on every event returned by
    ``get_recent_events()`` so that tampered entries are detectable.
    """
    if not key:
        return True
    if not event.hmac_signature:
        logger.warning("[AuditRepo] Event %s has no HMAC signature — possible tampering.", event.id)
        return False

    ts_iso = event.timestamp.isoformat() if hasattr(event.timestamp, "isoformat") else str(event.timestamp)
    expected = _compute_hmac(key, event.id, event.action, str(event.actor_id), ts_iso)
    return hmac.compare_digest(expected, event.hmac_signature)


def _model_to_event(model: AdminAuditLogModel) -> AuditEvent:
    metadata = model.details or {}
    target_id = model.target_id
    if target_id is not None and "target_id" not in metadata:
        metadata["target_id"] = str(target_id)

    ts = ensure_utc(model.timestamp) if model.timestamp is not None else utc_now()

    return AuditEvent(
        tenant_id=model.tenant_id,
        id=str(model.event_id),
        actor_id=UserId(str(model.actor_id)),
        action=str(model.action),
        metadata={str(k): v for k, v in metadata.items()},
        timestamp=ts,
        hmac_signature=model.hmac_signature,
    )


class SqlalchemyAuditRepo(AuditRepo):
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        hmac_key: str = "",
    ) -> None:
        self._session_factory = session_factory
        self._hmac_key = hmac_key

    @staticmethod
    def _parse_id(id_value: str | int | None) -> str | int | None:
        """Parse an ID that may be an int (legacy) or UUID string (auth).

        H-003: Returns int for legacy numeric IDs, str for UUIDs, None for None.
        """
        if id_value is None:
            return None
        try:
            return int(id_value)
        except (TypeError, ValueError):
            return str(id_value)

    async def log_event(self, event: AuditEvent) -> Result[None, AppError]:
        try:
            details_json = _encode_metadata(event.metadata)
        except ValueError as exc:
            logger.warning("[AuditRepo.log_event] Invalid metadata eid=%s: %s", event.id, exc)
            return Err(AppError.INVALID_INPUT)

        target_id_raw = event.metadata.get("target_id")
        target_id = self._parse_id(target_id_raw)

        eid = str(event.id)
        actor_id = self._parse_id(str(event.actor_id))
        ts = ensure_utc(event.timestamp) if isinstance(event.timestamp, datetime) else utc_now()
        current_tenant_id = TenantContext.get()

        ts_iso = ts.isoformat() if hasattr(ts, "isoformat") else str(ts)
        hmac_sig = _compute_hmac(self._hmac_key, eid, event.action, str(actor_id), ts_iso) if self._hmac_key else None

        try:
            async with self._session_factory() as session:
                existing = await session.get(AdminAuditLogModel, eid)
                if existing is not None:
                    return Ok(None)

                vals: dict[str, Any] = {
                    "event_id": eid,
                    "actor_id": actor_id,
                    "action": event.action,
                    "target_id": target_id,
                    "details": details_json,
                    "timestamp": ts,
                    "hmac_signature": hmac_sig,
                }
                if current_tenant_id is not None:
                    vals["tenant_id"] = str(current_tenant_id)
                session.add(AdminAuditLogModel(**vals))
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[AuditRepo.log_event] eid=%s: %s", eid, exc, exc_info=True)
            return Err(AppError.INTERNAL)

    async def log_events_batch(self, events: list[AuditEvent]) -> Result[int, AppError]:
        """Log multiple events in a single transaction."""
        if not events:
            return Ok(0)
        try:
            async with self._session_factory() as session:
                written = 0
                for event in events:
                    eid = str(event.id)
                    existing = await session.get(AdminAuditLogModel, eid)
                    if existing is not None:
                        continue
                    actor_id = self._parse_id(str(event.actor_id))
                    ts = ensure_utc(event.timestamp) if isinstance(event.timestamp, datetime) else utc_now()
                    ts_iso = ts.isoformat() if hasattr(ts, "isoformat") else str(ts)
                    hmac_sig = (
                        _compute_hmac(self._hmac_key, eid, event.action, str(actor_id), ts_iso)
                        if self._hmac_key
                        else None
                    )
                    current_tenant_id = TenantContext.get()
                    target_id_raw = event.metadata.get("target_id")
                    target_id = self._parse_id(target_id_raw)
                    vals: dict[str, Any] = {
                        "event_id": eid,
                        "actor_id": actor_id,
                        "action": event.action,
                        "target_id": target_id,
                        "details": _encode_metadata(event.metadata),
                        "timestamp": ts,
                        "hmac_signature": hmac_sig,
                    }
                    if current_tenant_id is not None:
                        vals["tenant_id"] = str(current_tenant_id)
                    session.add(AdminAuditLogModel(**vals))
                    written += 1
                await session.commit()
            return Ok(written)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[AuditRepo.log_events_batch] %s", exc, exc_info=True)
            return Err(AppError.INTERNAL)

    async def get_recent_events(self, limit: int) -> Result[list[AuditEvent], AppError]:
        if limit <= 0 or limit > _MAX_RECENT_LIMIT:
            logger.warning("[AuditRepo.get_recent_events] limit=%d out of range [1, %d].", limit, _MAX_RECENT_LIMIT)
            return Err(AppError.INVALID_INPUT)

        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(AdminAuditLogModel)
                    .order_by(AdminAuditLogModel.timestamp.desc(), AdminAuditLogModel.event_id.desc())
                    .limit(limit)
                )
                if tenant_id is not None:
                    stmt = stmt.where(AdminAuditLogModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                models = result.scalars().all()
            events = [_model_to_event(m) for m in models]
            # H-002: Verify HMAC signatures on all returned events.
            for ev in events:
                if not _verify_hmac(self._hmac_key, ev):
                    logger.warning(
                        "[AuditRepo] HMAC verification FAILED for event %s "
                        "(action=%s, actor=%s) — log tampering suspected.",
                        ev.id,
                        ev.action,
                        ev.actor_id,
                    )
            return Ok(events)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[AuditRepo.get_recent_events] %s", exc, exc_info=True)
            return Err(AppError.INTERNAL)

    async def get_recent_admin_grant_event(
        self,
        target_user_id: str,
    ) -> Result[AuditEvent | None, AppError]:
        """Most recent ``ADMIN_GRANTED`` event for a user (F-6.6 targeted read)."""
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(AdminAuditLogModel)
                    .where(
                        AdminAuditLogModel.action == "ADMIN_GRANTED",
                        AdminAuditLogModel.details["target_user_id"].as_string() == str(target_user_id),
                    )
                    .order_by(AdminAuditLogModel.timestamp.desc(), AdminAuditLogModel.event_id.desc())
                    .limit(1)
                )
                if tenant_id is not None:
                    stmt = stmt.where(AdminAuditLogModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
            if model is None:
                return Ok(None)
            event = _model_to_event(model)
            if not _verify_hmac(self._hmac_key, event):
                logger.warning(
                    "[AuditRepo] HMAC verification FAILED for ADMIN_GRANTED event %s — log tampering suspected.",
                    event.id,
                )
            return Ok(event)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[AuditRepo.get_recent_admin_grant_event] %s", exc, exc_info=True)
            return Err(AppError.INTERNAL)

    async def get_events_by_tenant(
        self,
        tenant_id: str,
        limit: int = 100,
    ) -> Result[list[AuditEvent], AppError]:
        """Return audit events scoped to a specific tenant."""
        if limit <= 0 or limit > _MAX_RECENT_LIMIT:
            return Err(AppError.INVALID_INPUT)
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(AdminAuditLogModel)
                    .where(AdminAuditLogModel.tenant_id == tenant_id)
                    .order_by(AdminAuditLogModel.timestamp.desc(), AdminAuditLogModel.event_id.desc())
                    .limit(limit)
                )
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok([_model_to_event(m) for m in models])
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[AuditRepo.get_events_by_tenant] %s", exc, exc_info=True)
            return Err(AppError.INTERNAL)

    async def get_events_by_actor(
        self,
        actor_id: str,
        offset: int = 0,
        limit: int = 20,
    ) -> Result[tuple[list[AuditEvent], int], AppError]:
        if offset < 0 or limit <= 0:
            return Err(AppError.INVALID_INPUT)
        parsed_actor_id = self._parse_id(actor_id)
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                count_stmt = select(func.count(AdminAuditLogModel.event_id)).where(
                    AdminAuditLogModel.actor_id == parsed_actor_id,
                )
                if tenant_id is not None:
                    count_stmt = count_stmt.where(
                        AdminAuditLogModel.tenant_id == str(tenant_id),
                    )
                count_result = await session.execute(count_stmt)
                total = count_result.scalar() or 0

                stmt = (
                    select(AdminAuditLogModel)
                    .where(AdminAuditLogModel.actor_id == parsed_actor_id)
                    .order_by(AdminAuditLogModel.timestamp.desc(), AdminAuditLogModel.event_id.desc())
                    .offset(offset)
                    .limit(limit)
                )
                if tenant_id is not None:
                    stmt = stmt.where(AdminAuditLogModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                models = result.scalars().all()
            events = [_model_to_event(m) for m in models]
            for ev in events:
                if not _verify_hmac(self._hmac_key, ev):
                    logger.warning(
                        "[AuditRepo] HMAC verification FAILED for event %s "
                        "(action=%s, actor=%s) — log tampering suspected.",
                        ev.id,
                        ev.action,
                        ev.actor_id,
                    )
            return Ok((events, total))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[AuditRepo.get_events_by_actor] %s", exc, exc_info=True)
            return Err(AppError.INTERNAL)
