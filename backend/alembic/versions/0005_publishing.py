"""Add platform account and publishing job tables."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005_publishing"
down_revision: str | None = "0004_authentication"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "platform_accounts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("platform", sa.String(length=24), nullable=False),
        sa.Column("external_account_id", sa.String(length=256), nullable=True),
        sa.Column("display_name", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("authorized_scopes", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("platform IN ('facebook', 'youtube')", name="ck_platform_account_platform"),
        sa.CheckConstraint(
            "status IN ('connected', 'authorized', 'expired', 'disconnected')",
            name="ck_platform_account_status",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_platform_accounts_platform", "platform_accounts", ["platform"])
    op.create_index("ix_platform_accounts_user_id", "platform_accounts", ["user_id"])

    op.create_table(
        "publishing_jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("platform_account_id", sa.Uuid(), nullable=False),
        sa.Column("script_id", sa.Uuid(), nullable=True),
        sa.Column("platform", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("external_post_id", sa.String(length=256), nullable=True),
        sa.Column("error_data", sa.JSON(), nullable=True),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("platform IN ('facebook', 'youtube')", name="ck_publishing_job_platform"),
        sa.CheckConstraint(
            "status IN ('draft', 'needs_approval', 'queued', 'publishing', 'succeeded', 'failed', 'cancelled')",
            name="ck_publishing_job_status",
        ),
        sa.ForeignKeyConstraint(["platform_account_id"], ["platform_accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["script_id"], ["scripts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key"),
    )
    op.create_index("ix_publishing_jobs_platform", "publishing_jobs", ["platform"])
    op.create_index("ix_publishing_jobs_platform_account_id", "publishing_jobs", ["platform_account_id"])
    op.create_index("ix_publishing_jobs_status", "publishing_jobs", ["status"])
    op.create_index("ix_publishing_jobs_user_id", "publishing_jobs", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_publishing_jobs_user_id", table_name="publishing_jobs")
    op.drop_index("ix_publishing_jobs_status", table_name="publishing_jobs")
    op.drop_index("ix_publishing_jobs_platform_account_id", table_name="publishing_jobs")
    op.drop_index("ix_publishing_jobs_platform", table_name="publishing_jobs")
    op.drop_table("publishing_jobs")
    op.drop_index("ix_platform_accounts_user_id", table_name="platform_accounts")
    op.drop_index("ix_platform_accounts_platform", table_name="platform_accounts")
    op.drop_table("platform_accounts")
