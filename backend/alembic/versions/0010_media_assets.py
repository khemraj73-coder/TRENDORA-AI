"""Add uploaded media assets with rights provenance."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0010_media_assets"
down_revision: str | None = "0009_trend_snapshots"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "media_assets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=100), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=False),
        sa.Column("provenance", sa.String(length=40), nullable=False),
        sa.Column("rights_status", sa.String(length=32), nullable=False),
        sa.Column("rights_note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("size_bytes > 0", name="ck_media_asset_size_positive"),
        sa.CheckConstraint(
            "rights_status IN ('unverified', 'user_confirmed')",
            name="ck_media_asset_rights_status",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("storage_key"),
        sa.UniqueConstraint("user_id", "sha256", name="uq_media_asset_user_checksum"),
    )
    op.create_index("ix_media_assets_user_id", "media_assets", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_media_assets_user_id", table_name="media_assets")
    op.drop_table("media_assets")
