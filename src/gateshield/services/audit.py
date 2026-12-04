"""Asynchronous audit logging and traffic analytics service."""

import logging
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from gateshield.db.models import RequestAuditLog

logger = logging.getLogger("gateshield.audit")


class AuditService:
    """Persists request audit logs and computes traffic analytics."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def record_request(
        self,
        *,
        request_id: str,
        client_id: str | None,
        method: str,
        path: str,
        upstream_service: str | None,
        status_code: int,
        latency_ms: float,
        rate_limit_decision: str,
        circuit_breaker_state: str,
    ) -> None:
        """Persist a single gateway request audit record without failing the caller."""
        try:
            await self._insert_log(
                request_id=request_id,
                client_id=client_id,
                method=method,
                path=path,
                upstream_service=upstream_service,
                status_code=status_code,
                latency_ms=latency_ms,
                rate_limit_decision=rate_limit_decision,
                circuit_breaker_state=circuit_breaker_state,
            )
        except IntegrityError:
            # If client_id is an unpersisted identifier (e.g. IP or test key),
            # retry with client_id=None so foreign-key constraints do not drop the log.
            if client_id is not None:
                try:
                    await self._insert_log(
                        request_id=request_id,
                        client_id=None,
                        method=method,
                        path=path,
                        upstream_service=upstream_service,
                        status_code=status_code,
                        latency_ms=latency_ms,
                        rate_limit_decision=rate_limit_decision,
                        circuit_breaker_state=circuit_breaker_state,
                    )
                    return
                except (SQLAlchemyError, RuntimeError, OSError) as retry_exc:
                    logger.error(
                        "audit.db_write_failed",
                        extra={
                            "request_id": request_id,
                            "path": path,
                            "error": str(retry_exc),
                        },
                    )
                    return
            logger.error(
                "audit.db_write_failed",
                extra={"request_id": request_id, "path": path, "error": "IntegrityError"},
            )
        except (SQLAlchemyError, RuntimeError, OSError) as exc:
            logger.error(
                "audit.db_write_failed",
                extra={
                    "request_id": request_id,
                    "path": path,
                    "error": str(exc),
                },
            )

    async def _insert_log(
        self,
        *,
        request_id: str,
        client_id: str | None,
        method: str,
        path: str,
        upstream_service: str | None,
        status_code: int,
        latency_ms: float,
        rate_limit_decision: str,
        circuit_breaker_state: str,
    ) -> None:
        async with self._session_factory() as session:
            entry = RequestAuditLog(
                request_id=request_id,
                client_id=client_id,
                method=method,
                path=path,
                upstream_service=upstream_service,
                status_code=status_code,
                latency_ms=latency_ms,
                rate_limit_decision=rate_limit_decision,
                circuit_breaker_state=circuit_breaker_state,
            )
            session.add(entry)
            await session.commit()

    async def list_logs(
        self,
        *,
        client_id: str | None = None,
        status_code: int | None = None,
        path: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[RequestAuditLog]:
        """Return recent audit logs ordered newest-first with optional filters."""
        clamped_limit = max(1, min(limit, 500))
        clamped_offset = max(0, offset)
        stmt = select(RequestAuditLog)
        if client_id is not None:
            stmt = stmt.where(RequestAuditLog.client_id == client_id)
        if status_code is not None:
            stmt = stmt.where(RequestAuditLog.status_code == status_code)
        if path is not None:
            stmt = stmt.where(RequestAuditLog.path == path)
        stmt = (
            stmt.order_by(RequestAuditLog.created_at.desc(), RequestAuditLog.id.desc())
            .limit(clamped_limit)
            .offset(clamped_offset)
        )
        async with self._session_factory() as session:
            result = await session.scalars(stmt)
            return list(result.all())

    async def get_analytics_summary(self) -> dict[str, Any]:
        """Compute aggregate traffic, latency, and error metrics from audit logs."""
        async with self._session_factory() as session:
            total_requests = (
                await session.scalar(select(func.count(RequestAuditLog.id)))
            ) or 0
            error_requests = (
                await session.scalar(
                    select(func.count(RequestAuditLog.id)).where(
                        RequestAuditLog.status_code >= 400
                    )
                )
            ) or 0
            rate_limited_requests = (
                await session.scalar(
                    select(func.count(RequestAuditLog.id)).where(
                        RequestAuditLog.rate_limit_decision.in_(["denied", "degraded_deny"])
                    )
                )
            ) or 0
            avg_latency = await session.scalar(select(func.avg(RequestAuditLog.latency_ms)))
            max_latency = await session.scalar(select(func.max(RequestAuditLog.latency_ms)))

            status_rows = (
                await session.execute(
                    select(RequestAuditLog.status_code, func.count(RequestAuditLog.id))
                    .group_by(RequestAuditLog.status_code)
                    .order_by(RequestAuditLog.status_code)
                )
            ).all()

            top_path_rows = (
                await session.execute(
                    select(RequestAuditLog.path, func.count(RequestAuditLog.id).label("cnt"))
                    .group_by(RequestAuditLog.path)
                    .order_by(func.count(RequestAuditLog.id).desc())
                    .limit(10)
                )
            ).all()

        return {
            "total_requests": int(total_requests),
            "error_requests": int(error_requests),
            "error_rate": round(error_requests / total_requests, 4) if total_requests else 0.0,
            "rate_limited_requests": int(rate_limited_requests),
            "avg_latency_ms": round(float(avg_latency or 0.0), 3),
            "max_latency_ms": round(float(max_latency or 0.0), 3),
            "status_breakdown": {str(code): int(count) for code, count in status_rows},
            "top_paths": [{"path": str(p), "count": int(c)} for p, c in top_path_rows],
        }
