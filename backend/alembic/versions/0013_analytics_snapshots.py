"""Add measured analytics snapshots for published videos."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0013_analytics_snapshots"
down_revision: str | None = "0012_render_jobs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "analytics_snapshots",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("publishing_job_id", sa.Uuid(), nullable=True),
        sa.Column("platform", sa.String(length=24), nullable=False),
        sa.Column("external_post_id", sa.String(length=256), nullable=False),
        sa.Column("metrics", sa.JSON(), nullable=False),
        sa.Column("source", sa.String(length=80), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "platform IN ('facebook', 'youtube')",
            name="ck_analytics_snapshot_platform",
        ),
        sa.ForeignKeyConstraint(
            ["publishing_job_id"],
            ["publishing_jobs.id"],
            name="fk_analytics_snapshots_publishing_job_id_publishing_jobs",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_analytics_snapshots_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_analytics_snapshots_user_id", "analytics_snapshots", ["user_id"])
    op.create_index(
        "ix_analytics_snapshots_publishing_job_id",
        "analytics_snapshots",
        ["publishing_job_id"],
    )
    op.create_index("ix_analytics_snapshots_platform", "analytics_snapshots", ["platform"])
    op.create_index(
        "ix_analytics_snapshots_external_post_id",
        "analytics_snapshots",
        ["external_post_id"],
    )
    op.create_index(
        "ix_analytics_snapshots_observed_at", "analytics_snapshots", ["observed_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_analytics_snapshots_observed_at", table_name="analytics_snapshots")
    op.drop_index("ix_analytics_snapshots_external_post_id", table_name="analytics_snapshots")
    op.drop_index("ix_analytics_snapshots_platform", table_name="analytics_snapshots")
    op.drop_index("ix_analytics_snapshots_publishing_job_id", table_name="analytics_snapshots")
    op.drop_index("ix_analytics_snapshots_user_id", table_name="analytics_snapshots")
    op.drop_table("analytics_snapshots")
