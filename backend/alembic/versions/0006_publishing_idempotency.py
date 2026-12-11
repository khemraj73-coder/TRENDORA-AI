"""Scope publishing idempotency keys per user."""

from collections.abc import Sequence

from alembic import op

revision: str = "0006_publishing_idempotency"
down_revision: str | None = "0005_publishing"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    legacy_constraint_name = (
        "publishing_jobs_idempotency_key_key"
        if op.get_bind().dialect.name == "postgresql"
        else "uq_publishing_jobs_idempotency_key"
    )
    with op.batch_alter_table(
        "publishing_jobs",
        naming_convention={"uq": "uq_%(table_name)s_%(column_0_name)s"},
    ) as batch_op:
        batch_op.drop_constraint(
            legacy_constraint_name,
            type_="unique",
        )
        batch_op.create_unique_constraint(
            "uq_publishing_job_user_idempotency",
            ["user_id", "idempotency_key"],
        )


def downgrade() -> None:
    with op.batch_alter_table("publishing_jobs") as batch_op:
        batch_op.drop_constraint("uq_publishing_job_user_idempotency", type_="unique")
        batch_op.create_unique_constraint(
            "uq_publishing_jobs_idempotency_key",
            ["idempotency_key"],
        )
