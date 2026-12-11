"""Add optional voiceover asset to render jobs."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0014_render_voiceover"
down_revision: str | None = "0013_analytics_snapshots"
branch_labels: str | Sequence[str] | None = None
depends_on: str | None = None


def upgrade() -> None:
    with op.batch_alter_table("render_jobs") as batch_op:
        batch_op.add_column(sa.Column("voiceover_media_asset_id", sa.Uuid(), nullable=True))
        batch_op.create_foreign_key(
            "fk_render_jobs_voiceover_media_asset_id_media_assets",
            "media_assets",
            ["voiceover_media_asset_id"],
            ["id"],
            ondelete="SET NULL",
        )
    op.create_index(
        "ix_render_jobs_voiceover_media_asset_id",
        "render_jobs",
        ["voiceover_media_asset_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_render_jobs_voiceover_media_asset_id", table_name="render_jobs")
    with op.batch_alter_table("render_jobs") as batch_op:
        batch_op.drop_constraint(
            "fk_render_jobs_voiceover_media_asset_id_media_assets",
            type_="foreignkey",
        )
        batch_op.drop_column("voiceover_media_asset_id")
