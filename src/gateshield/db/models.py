"""SQLAlchemy 2.0 ORM models for GateShield."""

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utc_now() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(UTC)


class Base(DeclarativeBase):
    """Declarative base for all GateShield ORM models."""


class ApiClient(Base):
    """Registered API client with hashed API-key metadata."""

    __tablename__ = "api_clients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    key_prefix: Mapped[str] = mapped_column(String(32), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    audit_logs: Mapped[list["RequestAuditLog"]] = relationship(back_populates="client")


class GatewayConfig(Base):
    """Persisted per-route rate-limit and gateway policy configuration."""

    __tablename__ = "gateway_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    route_pattern: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        index=True,
        nullable=False,
    )
    max_requests: Mapped[int] = mapped_column(Integer, nullable=False)
    window_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )


class RequestAuditLog(Base):
    """Persistent audit trail of gateway requests and resilience decisions."""

    __tablename__ = "request_audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    request_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    client_id: Mapped[str | None] = mapped_column(
        String(64),
        ForeignKey("api_clients.client_id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    method: Mapped[str] = mapped_column(String(16), nullable=False)
    path: Mapped[str] = mapped_column(String(512), index=True, nullable=False)
    upstream_service: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status_code: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    rate_limit_decision: Mapped[str] = mapped_column(String(32), nullable=False)
    circuit_breaker_state: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        index=True,
        nullable=False,
    )

    client: Mapped[ApiClient | None] = relationship(back_populates="audit_logs")


class AnomalyEvent(Base):
    """Persisted ML-detected traffic anomaly for a client time window."""

    __tablename__ = "anomaly_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    window_start: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
        nullable=False,
    )
    client_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    anomaly_score: Mapped[float] = mapped_column(Float, nullable=False)
    request_count: Mapped[int] = mapped_column(Integer, nullable=False)
    error_rate: Mapped[float] = mapped_column(Float, nullable=False)
    rate_limited_ratio: Mapped[float] = mapped_column(Float, nullable=False)
    avg_latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    p95_latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    unique_paths: Mapped[int] = mapped_column(Integer, nullable=False)
    reasons_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        index=True,
        nullable=False,
    )


class PolicyRecommendation(Base):
    """Human-in-the-loop rate-limit policy recommendation generated from anomalies."""

    __tablename__ = "policy_recommendations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    anomaly_event_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("anomaly_events.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    client_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    route_pattern: Mapped[str] = mapped_column(String(255), nullable=False)
    current_max_requests: Mapped[int] = mapped_column(Integer, nullable=False)
    recommended_max_requests: Mapped[int] = mapped_column(Integer, nullable=False)
    window_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32),
        default="pending",
        index=True,
        nullable=False,
    )
    reviewed_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        index=True,
        nullable=False,
    )
