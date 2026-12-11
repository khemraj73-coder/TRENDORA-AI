"""Add authentication fields to users."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004_authentication"
down_revision: str | None = "0003_content_domain"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(
            sa.Column("password_hash", sa.String(length=255), nullable=False, server_default="")
        )
        batch_op.add_column(
            sa.Column("role", sa.String(length=32), nullable=False, server_default="owner")
        )
        batch_op.add_column(
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.false())
        )


def downgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_column("is_active")
        batch_op.drop_column("role")
        batch_op.drop_column("password_hash")
