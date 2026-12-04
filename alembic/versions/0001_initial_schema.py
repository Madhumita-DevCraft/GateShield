"""Initial database schema: api_clients, gateway_configs, request_audit_logs.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "api_clients",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("client_id", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("key_prefix", sa.String(length=32), nullable=False),
        sa.Column("key_hash", sa.String(length=128), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_api_clients_client_id", "api_clients", ["client_id"], unique=True)
    op.create_index("ix_api_clients_key_hash", "api_clients", ["key_hash"], unique=True)

    op.create_table(
        "gateway_configs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("route_pattern", sa.String(length=255), nullable=False),
        sa.Column("max_requests", sa.Integer(), nullable=False),
        sa.Column("window_seconds", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_gateway_configs_route_pattern",
        "gateway_configs",
        ["route_pattern"],
        unique=True,
    )

    op.create_table(
        "request_audit_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("request_id", sa.String(length=128), nullable=False),
        sa.Column("client_id", sa.String(length=64), nullable=True),
        sa.Column("method", sa.String(length=16), nullable=False),
        sa.Column("path", sa.String(length=512), nullable=False),
        sa.Column("upstream_service", sa.String(length=255), nullable=True),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("latency_ms", sa.Float(), nullable=False),
        sa.Column("rate_limit_decision", sa.String(length=32), nullable=False),
        sa.Column("circuit_breaker_state", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["client_id"],
            ["api_clients.client_id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_request_audit_logs_request_id", "request_audit_logs", ["request_id"])
    op.create_index("ix_request_audit_logs_client_id", "request_audit_logs", ["client_id"])
    op.create_index("ix_request_audit_logs_path", "request_audit_logs", ["path"])
    op.create_index("ix_request_audit_logs_status_code", "request_audit_logs", ["status_code"])
    op.create_index("ix_request_audit_logs_created_at", "request_audit_logs", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_request_audit_logs_created_at", table_name="request_audit_logs")
    op.drop_index("ix_request_audit_logs_status_code", table_name="request_audit_logs")
    op.drop_index("ix_request_audit_logs_path", table_name="request_audit_logs")
    op.drop_index("ix_request_audit_logs_client_id", table_name="request_audit_logs")
    op.drop_index("ix_request_audit_logs_request_id", table_name="request_audit_logs")
    op.drop_table("request_audit_logs")

    op.drop_index("ix_gateway_configs_route_pattern", table_name="gateway_configs")
    op.drop_table("gateway_configs")

    op.drop_index("ix_api_clients_key_hash", table_name="api_clients")
    op.drop_index("ix_api_clients_client_id", table_name="api_clients")
    op.drop_table("api_clients")
