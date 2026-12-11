"""Create initial user, task, trend, and memory tables."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
    )
    op.create_table(
        "user_profiles",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("goals", sa.Text(), nullable=False),
        sa.Column("target_audience", sa.Text(), nullable=False),
        sa.Column("preferred_languages", sa.JSON(), nullable=False),
        sa.Column("restricted_topics", sa.JSON(), nullable=False),
        sa.Column("brand_settings", sa.JSON(), nullable=False),
        sa.Column("publishing_frequency", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "publishing_frequency >= 0", name="ck_profile_frequency_nonnegative"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )

    op.create_table(
        "agent_tasks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("task_type", sa.String(length=80), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("input_data", sa.JSON(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("deadline", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'needs_approval', 'succeeded', 'failed', 'cancelled')",
            name="ck_agent_task_status",
        ),
        sa.CheckConstraint("attempts >= 0", name="ck_agent_task_attempts_nonnegative"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "idempotency_key", name="uq_agent_task_user_idempotency"),
    )
    op.create_index("ix_agent_tasks_status", "agent_tasks", ["status"])
    op.create_index("ix_agent_tasks_user_id", "agent_tasks", ["user_id"])

    op.create_table(
        "trend_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("source", sa.String(length=80), nullable=False),
        sa.Column("source_record_id", sa.String(length=256), nullable=True),
        sa.Column("topic", sa.String(length=300), nullable=False),
        sa.Column("category", sa.String(length=100), nullable=True),
        sa.Column("source_url", sa.String(length=2048), nullable=True),
        sa.Column("measured_data", sa.JSON(), nullable=False),
        sa.Column("confidence_estimate", sa.Double(), nullable=True),
        sa.Column("opportunity_score_estimate", sa.Double(), nullable=True),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "confidence_estimate IS NULL OR (confidence_estimate >= 0 AND confidence_estimate <= 1)",
            name="ck_trend_confidence_range",
        ),
        sa.CheckConstraint(
            "opportunity_score_estimate IS NULL OR "
            "(opportunity_score_estimate >= 0 AND opportunity_score_estimate <= 100)",
            name="ck_trend_opportunity_range",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source", "source_record_id", name="uq_trend_source_record"),
    )
    op.create_index("ix_trend_records_observed_at", "trend_records", ["observed_at"])
    op.create_index("ix_trend_records_source", "trend_records", ["source"])
    op.create_index("ix_trend_records_topic", "trend_records", ["topic"])

    op.create_table(
        "memory_entries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("category", sa.String(length=80), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("origin", sa.String(length=80), nullable=False),
        sa.Column("is_verified_user_preference", sa.Boolean(), nullable=False),
        sa.Column("confidence", sa.Double(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "confidence IS NULL OR (confidence >= 0 AND confidence <= 1)",
            name="ck_memory_confidence_range",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_memory_entries_category", "memory_entries", ["category"])
    op.create_index("ix_memory_entries_user_id", "memory_entries", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_memory_entries_user_id", table_name="memory_entries")
    op.drop_index("ix_memory_entries_category", table_name="memory_entries")
    op.drop_table("memory_entries")
    op.drop_index("ix_trend_records_topic", table_name="trend_records")
    op.drop_index("ix_trend_records_source", table_name="trend_records")
    op.drop_index("ix_trend_records_observed_at", table_name="trend_records")
    op.drop_table("trend_records")
    op.drop_index("ix_agent_tasks_user_id", table_name="agent_tasks")
    op.drop_index("ix_agent_tasks_status", table_name="agent_tasks")
    op.drop_table("agent_tasks")
    op.drop_table("user_profiles")
    op.drop_table("users")
