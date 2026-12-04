"""Read-only AI monitoring assistant grounded in live gateway telemetry."""

import json
import logging
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from gateshield.db.models import AnomalyEvent, PolicyRecommendation
from gateshield.services.audit import AuditService
from gateshield.services.circuit_breaker import CircuitBreaker
from gateshield.services.load_balancer import RoundRobinLoadBalancer

logger = logging.getLogger("gateshield.ml.assistant")


class MonitoringAssistantService:
    """Answers operational questions strictly read-only from gateway telemetry."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        audit_service: AuditService,
        load_balancer: RoundRobinLoadBalancer | None = None,
        circuit_breaker: CircuitBreaker | None = None,
        llm_url: str | None = None,
        llm_api_key: str | None = None,
        llm_model: str = "gpt-4o-mini",
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._audit_service = audit_service
        self._load_balancer = load_balancer
        self._circuit_breaker = circuit_breaker
        self._llm_url = llm_url
        self._llm_api_key = llm_api_key
        self._llm_model = llm_model
        self._http_client = http_client

    async def _collect_evidence(self) -> dict[str, Any]:
        analytics = await self._audit_service.get_analytics_summary()

        async with self._session_factory() as session:
            anomalies = (
                await session.scalars(
                    select(AnomalyEvent)
                    .order_by(AnomalyEvent.detected_at.desc(), AnomalyEvent.id.desc())
                    .limit(5)
                )
            ).all()
            pending_recs = (
                await session.scalar(
                    select(func.count(PolicyRecommendation.id)).where(
                        PolicyRecommendation.status == "pending"
                    )
                )
            ) or 0

        recent_anomalies = [
            {
                "id": item.id,
                "client_id": item.client_id,
                "anomaly_score": item.anomaly_score,
                "request_count": item.request_count,
                "error_rate": item.error_rate,
                "reasons": json.loads(item.reasons_json or "[]"),
                "window_start": item.window_start.isoformat(),
            }
            for item in anomalies
        ]

        cb_snapshot = (
            {"enabled": True, **self._circuit_breaker.status_snapshot()}
            if self._circuit_breaker is not None
            else {"enabled": False}
        )
        upstreams = (
            self._load_balancer.status_snapshot() if self._load_balancer is not None else []
        )

        return {
            "analytics": analytics,
            "recent_anomalies": recent_anomalies,
            "pending_recommendations": int(pending_recs),
            "circuit_breaker": cb_snapshot,
            "upstreams": upstreams,
        }

    @staticmethod
    def _build_grounded_answer(question: str, evidence: dict[str, Any]) -> str:
        q = question.lower()
        analytics = evidence["analytics"]
        anomalies = evidence["recent_anomalies"]
        pending_recs = evidence["pending_recommendations"]
        cb = evidence["circuit_breaker"]
        upstreams = evidence["upstreams"]

        parts: list[str] = []

        if any(k in q for k in ("anomal", "spike", "burst", "attack", "suspect", "client")):
            if anomalies:
                top = anomalies[0]
                reasons = ", ".join(top["reasons"]) if top["reasons"] else "unusual pattern"
                parts.append(
                    f"Detected {len(anomalies)} recent anomaly event(s). "
                    f"Most recent: client '{top['client_id']}' "
                    f"(requests={top['request_count']}, error_rate={top['error_rate']:.2f}, "
                    f"score={top['anomaly_score']:.4f}, reasons: {reasons})."
                )
            else:
                parts.append("No traffic anomalies have been recorded recently.")
            parts.append(f"Pending human-in-the-loop rate-limit recommendations: {pending_recs}.")

        if any(k in q for k in ("latency", "slow", "p95", "speed", "performance")):
            parts.append(
                f"Average latency is {analytics['avg_latency_ms']} ms "
                f"(max {analytics['max_latency_ms']} ms) across "
                f"{analytics['total_requests']} total requests."
            )

        if any(k in q for k in ("error", "fail", "429", "500", "502", "503", "504", "rate")):
            parts.append(
                f"Error requests: {analytics['error_requests']}/{analytics['total_requests']} "
                f"(error_rate={analytics['error_rate']:.2%}), "
                f"rate_limited_requests={analytics['rate_limited_requests']}, "
                f"status_breakdown={analytics['status_breakdown']}."
            )

        if any(k in q for k in ("health", "upstream", "circuit", "breaker", "down")):
            healthy = sum(1 for u in upstreams if u.get("healthy"))
            cb_state = cb.get("state", "DISABLED") if cb.get("enabled") else "DISABLED"
            parts.append(
                f"Circuit breaker state: {cb_state}. "
                f"Healthy upstreams: {healthy}/{len(upstreams)}."
            )

        if not parts:
            healthy = sum(1 for u in upstreams if u.get("healthy"))
            cb_state = cb.get("state", "DISABLED") if cb.get("enabled") else "DISABLED"
            parts.append(
                f"Gateway summary: {analytics['total_requests']} requests, "
                f"error_rate={analytics['error_rate']:.2%}, "
                f"avg_latency={analytics['avg_latency_ms']} ms, "
                f"rate_limited={analytics['rate_limited_requests']}, "
                f"recent_anomalies={len(anomalies)}, "
                f"pending_recommendations={pending_recs}, "
                f"circuit_breaker={cb_state}, "
                f"healthy_upstreams={healthy}/{len(upstreams)}."
            )

        return " ".join(parts)

    async def _try_llm_answer(self, question: str, evidence: dict[str, Any]) -> str | None:
        if not self._llm_url or not self._llm_api_key or self._http_client is None:
            return None
        system_prompt = (
            "You are GateShield's read-only monitoring assistant. "
            "Answer concisely using ONLY the provided JSON telemetry. "
            "Never invent metrics or claim to have modified any configuration."
        )
        user_prompt = f"Question: {question}\n\nTelemetry:\n{json.dumps(evidence)}"
        try:
            resp = await self._http_client.post(
                self._llm_url,
                headers={"Authorization": f"Bearer {self._llm_api_key}"},
                json={
                    "model": self._llm_model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "temperature": 0.1,
                },
                timeout=8.0,
            )
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            return str(content).strip()
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
            logger.warning("ai.assistant_llm_fallback", extra={"error": str(exc)})
            return None

    async def answer_question(self, question: str) -> dict[str, Any]:
        """Answer an operational question strictly read-only from live telemetry."""
        evidence = await self._collect_evidence()
        llm_answer = await self._try_llm_answer(question, evidence)
        if llm_answer:
            return {
                "answer": llm_answer,
                "mode": "llm_assisted",
                "read_only": True,
                "evidence": evidence,
            }
        return {
            "answer": self._build_grounded_answer(question, evidence),
            "mode": "grounded_local",
            "read_only": True,
            "evidence": evidence,
        }
