"""Add policy_recommendations table for human-in-the-loop rate-limit approvals.

Revision ID: 0003_policy_recommendations
Revises: 0002_anomaly_events
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_policy_recommendations"
down_revision: str | None = "0002_anomaly_events"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "policy_recommendations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("anomaly_event_id", sa.Integer(), nullable=True),
        sa.Column("client_id", sa.String(length=64), nullable=False),
        sa.Column("route_pattern", sa.String(length=255), nullable=False),
        sa.Column("current_max_requests", sa.Integer(), nullable=False),
        sa.Column("recommended_max_requests", sa.Integer(), nullable=False),
        sa.Column("window_seconds", sa.Integer(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("reviewed_by", sa.String(length=120), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["anomaly_event_id"],
            ["anomaly_events.id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_policy_recommendations_anomaly_event_id",
        "policy_recommendations",
        ["anomaly_event_id"],
    )
    op.create_index(
        "ix_policy_recommendations_client_id",
        "policy_recommendations",
        ["client_id"],
    )
    op.create_index(
        "ix_policy_recommendations_status",
        "policy_recommendations",
        ["status"],
    )
    op.create_index(
        "ix_policy_recommendations_created_at",
        "policy_recommendations",
        ["created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_policy_recommendations_created_at", table_name="policy_recommendations")
    op.drop_index("ix_policy_recommendations_status", table_name="policy_recommendations")
    op.drop_index("ix_policy_recommendations_client_id", table_name="policy_recommendations")
    op.drop_index(
        "ix_policy_recommendations_anomaly_event_id",
        table_name="policy_recommendations",
    )
    op.drop_table("policy_recommendations")
