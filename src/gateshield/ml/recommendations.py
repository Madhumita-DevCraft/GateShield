"""Human-in-the-loop rate-limit recommendation generator and approval service."""

import json
import logging

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from gateshield.db.models import (
    AnomalyEvent,
    GatewayConfig,
    PolicyRecommendation,
    RequestAuditLog,
    utc_now,
)
from gateshield.services.rate_limit_store import RateLimitPolicyStore

logger = logging.getLogger("gateshield.ml.recommendations")


class RecommendationService:
    """Generates pending rate-limit recommendations and applies them only upon human approval."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        policy_store: RateLimitPolicyStore,
    ) -> None:
        self._session_factory = session_factory
        self._policy_store = policy_store

    async def _top_route_for_client(self, session: AsyncSession, client_id: str) -> str:
        stmt = (
            select(RequestAuditLog.path, func.count(RequestAuditLog.id).label("cnt"))
            .where(RequestAuditLog.client_id == client_id)
            .group_by(RequestAuditLog.path)
            .order_by(func.count(RequestAuditLog.id).desc())
            .limit(1)
        )
        row = (await session.execute(stmt)).first()
        if row is None:
            return "/proxy/*"
        return str(row[0])

    async def generate_from_anomalies(self, *, limit: int = 50) -> list[PolicyRecommendation]:
        """Create pending rate-limit recommendations from unreviewed anomaly events."""
        created: list[PolicyRecommendation] = []
        route_rules = self._policy_store.get_route_rules()
        default_rule = self._policy_store.get_default_rule()

        async with self._session_factory() as session:
            existing_ids = set(
                (
                    await session.scalars(
                        select(PolicyRecommendation.anomaly_event_id).where(
                            PolicyRecommendation.anomaly_event_id.is_not(None)
                        )
                    )
                ).all()
            )
            anomalies = (
                await session.scalars(
                    select(AnomalyEvent)
                    .order_by(AnomalyEvent.detected_at.desc(), AnomalyEvent.id.desc())
                    .limit(max(1, min(limit, 200)))
                )
            ).all()

            for event in anomalies:
                if event.id in existing_ids:
                    continue

                route_pattern = await self._top_route_for_client(session, event.client_id)
                current_rule = route_rules.get(route_pattern, default_rule)
                reasons = json.loads(event.reasons_json or "[]")

                # Tighten rate limit conservatively (50% reduction, floor of 5 requests/window)
                # when burst/abuse signals are present; otherwise suggest a 25% reduction.
                if any(
                    tag in reasons
                    for tag in (
                        "elevated_request_count",
                        "high_rate_limited_ratio",
                        "high_error_rate",
                    )
                ):
                    recommended_max = max(5, current_rule.max_requests // 2)
                else:
                    recommended_max = max(5, int(current_rule.max_requests * 0.75))

                reason_text = ", ".join(reasons) if reasons else "anomalous_traffic_pattern"
                rationale = (
                    f"Anomaly #{event.id} for client '{event.client_id}' on '{route_pattern}' "
                    f"({reason_text}; requests={event.request_count}, "
                    f"error_rate={event.error_rate:.2f}, score={event.anomaly_score:.4f}). "
                    f"Recommend tightening limit from {current_rule.max_requests} to "
                    f"{recommended_max} requests per {current_rule.window_seconds}s."
                )

                rec = PolicyRecommendation(
                    anomaly_event_id=event.id,
                    client_id=event.client_id,
                    route_pattern=route_pattern,
                    current_max_requests=current_rule.max_requests,
                    recommended_max_requests=recommended_max,
                    window_seconds=current_rule.window_seconds,
                    rationale=rationale,
                    status="pending",
                )
                session.add(rec)
                created.append(rec)

            if created:
                await session.commit()
                for rec in created:
                    await session.refresh(rec)
        return created

    async def list_recommendations(
        self,
        *,
        status_filter: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[PolicyRecommendation]:
        """List policy recommendations ordered newest-first."""
        stmt = select(PolicyRecommendation)
        if status_filter is not None:
            stmt = stmt.where(PolicyRecommendation.status == status_filter)
        stmt = (
            stmt.order_by(
                PolicyRecommendation.created_at.desc(),
                PolicyRecommendation.id.desc(),
            )
            .limit(max(1, min(limit, 500)))
            .offset(max(0, offset))
        )
        async with self._session_factory() as session:
            rows = await session.scalars(stmt)
            return list(rows.all())

    async def approve_recommendation(
        self,
        recommendation_id: int,
        *,
        reviewed_by: str = "admin",
    ) -> PolicyRecommendation | None:
        """Approve a pending recommendation and apply it to the active rate-limit store."""
        async with self._session_factory() as session:
            rec = await session.get(PolicyRecommendation, recommendation_id)
            if rec is None:
                return None
            if rec.status != "pending":
                raise ValueError(f"Recommendation {recommendation_id} is already '{rec.status}'.")

            rec.status = "approved"
            rec.reviewed_by = reviewed_by
            rec.reviewed_at = utc_now()

            existing_cfg = await session.scalar(
                select(GatewayConfig).where(GatewayConfig.route_pattern == rec.route_pattern)
            )
            if existing_cfg is not None:
                existing_cfg.max_requests = rec.recommended_max_requests
                existing_cfg.window_seconds = rec.window_seconds
            else:
                session.add(
                    GatewayConfig(
                        route_pattern=rec.route_pattern,
                        max_requests=rec.recommended_max_requests,
                        window_seconds=rec.window_seconds,
                    )
                )

            await session.commit()
            await session.refresh(rec)

        self._policy_store.set_route_rule(
            rec.route_pattern,
            rec.recommended_max_requests,
            rec.window_seconds,
        )
        logger.info(
            "ai.recommendation_approved",
            extra={
                "recommendation_id": rec.id,
                "route": rec.route_pattern,
                "max_requests": rec.recommended_max_requests,
            },
        )
        return rec

    async def reject_recommendation(
        self,
        recommendation_id: int,
        *,
        reviewed_by: str = "admin",
    ) -> PolicyRecommendation | None:
        """Reject a pending recommendation without modifying any active rate-limit rules."""
        async with self._session_factory() as session:
            rec = await session.get(PolicyRecommendation, recommendation_id)
            if rec is None:
                return None
            if rec.status != "pending":
                raise ValueError(f"Recommendation {recommendation_id} is already '{rec.status}'.")

            rec.status = "rejected"
            rec.reviewed_by = reviewed_by
            rec.reviewed_at = utc_now()
            await session.commit()
            await session.refresh(rec)

        logger.info(
            "ai.recommendation_rejected",
            extra={"recommendation_id": rec.id, "route": rec.route_pattern},
        )
        return rec
