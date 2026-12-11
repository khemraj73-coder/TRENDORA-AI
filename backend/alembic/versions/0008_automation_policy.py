"""Add user-controlled automation permission policies."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0008_automation_policy"
down_revision: str | None = "0007_oauth_credentials"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "automation_policies",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("mode", sa.String(length=24), nullable=False),
        sa.Column("allowed_platforms", sa.JSON(), nullable=False),
        sa.Column("allowed_topics", sa.JSON(), nullable=False),
        sa.Column("restricted_topics", sa.JSON(), nullable=False),
        sa.Column("daily_publish_limit", sa.Integer(), nullable=False),
        sa.Column("max_resource_units", sa.Integer(), nullable=False),
        sa.Column("emergency_stop", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "mode IN ('manual', 'assisted', 'autonomous')",
            name="ck_automation_policy_mode",
        ),
        sa.CheckConstraint("daily_publish_limit >= 0", name="ck_policy_daily_limit_nonnegative"),
        sa.CheckConstraint("max_resource_units > 0", name="ck_policy_resources_positive"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )


def downgrade() -> None:
    op.drop_table("automation_policies")
