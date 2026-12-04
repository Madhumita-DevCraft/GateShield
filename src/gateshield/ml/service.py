"""Service layer orchestrating ML training, anomaly detection, and persistence."""

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from gateshield.db.models import AnomalyEvent, RequestAuditLog
from gateshield.ml.anomaly_detector import TrafficAnomalyDetector
from gateshield.ml.features import extract_window_features

logger = logging.getLogger("gateshield.ml.service")


class IntelligenceService:
    """Isolated ML intelligence service reading audit logs and storing anomalies."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        window_seconds: int = 60,
        contamination: float = 0.05,
        model_path: str | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._window_seconds = window_seconds
        self._contamination = contamination
        self._model_path = Path(model_path) if model_path else None
        self._detector = TrafficAnomalyDetector(contamination=contamination)
        if self._model_path and self._model_path.exists():
            try:
                self._detector = TrafficAnomalyDetector.load(self._model_path)
            except (OSError, TypeError, ValueError) as exc:
                logger.warning(
                    "ml.model_load_failed",
                    extra={"path": str(self._model_path), "error": str(exc)},
                )

    @property
    def is_trained(self) -> bool:
        return self._detector.is_trained

    async def _fetch_audit_logs(self, limit: int) -> list[RequestAuditLog]:
        stmt = (
            select(RequestAuditLog)
            .order_by(RequestAuditLog.created_at.desc(), RequestAuditLog.id.desc())
            .limit(max(1, min(limit, 10000)))
        )
        async with self._session_factory() as session:
            rows = await session.scalars(stmt)
            return list(rows.all())

    async def train_from_audit_logs(
        self,
        *,
        window_seconds: int | None = None,
        limit: int = 5000,
    ) -> dict[str, Any]:
        """Train the Isolation Forest detector on historical request audit logs."""
        effective_window = window_seconds or self._window_seconds
        logs = await self._fetch_audit_logs(limit)
        windows = extract_window_features(logs, window_seconds=effective_window)
        detector = TrafficAnomalyDetector(contamination=self._contamination)
        summary = detector.fit(windows)
        self._detector = detector
        if self._model_path is not None:
            self._detector.save(self._model_path)
            summary["model_path"] = str(self._model_path)
        logger.info("ml.model_trained", extra={"sample_count": summary["sample_count"]})
        return summary

    async def detect_anomalies(
        self,
        *,
        window_seconds: int | None = None,
        limit: int = 2000,
        persist: bool = True,
    ) -> dict[str, Any]:
        """Evaluate recent traffic windows and optionally persist flagged anomalies."""
        if not self._detector.is_trained:
            raise RuntimeError("Anomaly detector is not trained yet.")

        effective_window = window_seconds or self._window_seconds
        logs = await self._fetch_audit_logs(limit)
        windows = extract_window_features(logs, window_seconds=effective_window)
        results = self._detector.detect(windows)
        anomalies = [res for res in results if res.is_anomaly]

        if persist and anomalies:
            async with self._session_factory() as session:
                for item in anomalies:
                    session.add(
                        AnomalyEvent(
                            window_start=datetime.fromisoformat(item.window_start),
                            client_id=item.client_id,
                            anomaly_score=item.anomaly_score,
                            request_count=item.request_count,
                            error_rate=item.error_rate,
                            rate_limited_ratio=item.rate_limited_ratio,
                            avg_latency_ms=item.avg_latency_ms,
                            p95_latency_ms=item.p95_latency_ms,
                            unique_paths=item.unique_paths,
                            reasons_json=json.dumps(item.reasons),
                        )
                    )
                await session.commit()

        return {
            "windows_evaluated": len(windows),
            "anomalies_detected": len(anomalies),
            "anomalies": [item.to_dict() for item in anomalies],
        }

    async def list_anomalies(
        self,
        *,
        client_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[AnomalyEvent]:
        """Return persisted anomaly events ordered newest-first."""
        stmt = select(AnomalyEvent)
        if client_id is not None:
            stmt = stmt.where(AnomalyEvent.client_id == client_id)
        stmt = (
            stmt.order_by(AnomalyEvent.detected_at.desc(), AnomalyEvent.id.desc())
            .limit(max(1, min(limit, 500)))
            .offset(max(0, offset))
        )
        async with self._session_factory() as session:
            rows = await session.scalars(stmt)
            return list(rows.all())
