"""Associate publishing jobs with uploaded media assets."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0011_publishing_media_asset"
down_revision: str | None = "0010_media_assets"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("publishing_jobs") as batch_op:
        batch_op.add_column(sa.Column("media_asset_id", sa.Uuid(), nullable=True))
        batch_op.create_foreign_key(
            "fk_publishing_jobs_media_asset_id_media_assets",
            "media_assets",
            ["media_asset_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_unique_constraint(
            "uq_publishing_job_account_media",
            ["platform_account_id", "media_asset_id"],
        )
    op.create_index(
        "ix_publishing_jobs_media_asset_id",
        "publishing_jobs",
        ["media_asset_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_publishing_jobs_media_asset_id", table_name="publishing_jobs")
    with op.batch_alter_table("publishing_jobs") as batch_op:
        batch_op.drop_constraint("uq_publishing_job_account_media", type_="unique")
        batch_op.drop_constraint(
            "fk_publishing_jobs_media_asset_id_media_assets",
            type_="foreignkey",
        )
        batch_op.drop_column("media_asset_id")
