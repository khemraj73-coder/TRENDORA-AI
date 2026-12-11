"""Persist individual sourced trend observations."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0009_trend_snapshots"
down_revision: str | None = "0008_automation_policy"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "trend_snapshots",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("trend_id", sa.Uuid(), nullable=False),
        sa.Column("measured_data", sa.JSON(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["trend_id"], ["trend_records.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_trend_snapshots_observed_at", "trend_snapshots", ["observed_at"])
    op.create_index("ix_trend_snapshots_trend_id", "trend_snapshots", ["trend_id"])


def downgrade() -> None:
    op.drop_index("ix_trend_snapshots_trend_id", table_name="trend_snapshots")
    op.drop_index("ix_trend_snapshots_observed_at", table_name="trend_snapshots")
    op.drop_table("trend_snapshots")
