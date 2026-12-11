"""Add bounded render jobs for vertical video production."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0012_render_jobs"
down_revision: str | None = "0011_publishing_media_asset"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "render_jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("source_media_asset_id", sa.Uuid(), nullable=False),
        sa.Column("storyboard_id", sa.Uuid(), nullable=True),
        sa.Column("output_media_asset_id", sa.Uuid(), nullable=True),
        sa.Column("profile", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("progress", sa.Integer(), nullable=False),
        sa.Column("max_duration_seconds", sa.Integer(), nullable=False),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False),
        sa.Column("max_output_bytes", sa.BigInteger(), nullable=False),
        sa.Column("output_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("output_sha256", sa.String(length=64), nullable=True),
        sa.Column("output_duration_seconds", sa.Float(), nullable=True),
        sa.Column("error_data", sa.JSON(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')",
            name="ck_render_job_status",
        ),
        sa.CheckConstraint(
            "progress >= 0 AND progress <= 100",
            name="ck_render_job_progress_range",
        ),
        sa.CheckConstraint(
            "attempts >= 0", name="ck_render_job_attempts_nonnegative"
        ),
        sa.CheckConstraint(
            "max_duration_seconds > 0", name="ck_render_job_duration_positive"
        ),
        sa.CheckConstraint(
            "timeout_seconds > 0", name="ck_render_job_timeout_positive"
        ),
        sa.CheckConstraint(
            "max_output_bytes > 0", name="ck_render_job_output_limit_positive"
        ),
        sa.ForeignKeyConstraint(
            ["output_media_asset_id"],
            ["media_assets.id"],
            name="fk_render_jobs_output_media_asset_id_media_assets",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["source_media_asset_id"],
            ["media_assets.id"],
            name="fk_render_jobs_source_media_asset_id_media_assets",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["storyboard_id"],
            ["storyboards.id"],
            name="fk_render_jobs_storyboard_id_storyboards",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_render_jobs_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id",
            "idempotency_key",
            name="uq_render_job_user_idempotency",
        ),
    )
    op.create_index("ix_render_jobs_user_id", "render_jobs", ["user_id"])
    op.create_index(
        "ix_render_jobs_source_media_asset_id",
        "render_jobs",
        ["source_media_asset_id"],
    )
    op.create_index(
        "ix_render_jobs_output_media_asset_id",
        "render_jobs",
        ["output_media_asset_id"],
    )
    op.create_index("ix_render_jobs_status", "render_jobs", ["status"])


def downgrade() -> None:
    op.drop_index("ix_render_jobs_status", table_name="render_jobs")
    op.drop_index("ix_render_jobs_output_media_asset_id", table_name="render_jobs")
    op.drop_index("ix_render_jobs_source_media_asset_id", table_name="render_jobs")
    op.drop_index("ix_render_jobs_user_id", table_name="render_jobs")
    op.drop_table("render_jobs")
