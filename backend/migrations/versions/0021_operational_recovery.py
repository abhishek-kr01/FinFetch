"""Identify recovery targets without exposing job keys and persist restricted budgets."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0021_operational_recovery"
down_revision = "0020_internal_admin"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "audit_events",
        sa.Column(
            "change",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "jobs",
        sa.Column(
            "admin_ref",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
    )
    op.add_column(
        "jobs",
        sa.Column("manual_retries", sa.Integer(), server_default="0", nullable=False),
    )
    op.create_unique_constraint("uq_jobs_admin_ref", "jobs", ["admin_ref"])
    op.create_check_constraint(
        op.f("ck_jobs_manual_retries"), "jobs", "manual_retries BETWEEN 0 AND 1"
    )
    op.add_column("provider_budgets", sa.Column("minute_override", sa.Integer()))
    op.add_column("provider_budgets", sa.Column("day_override", sa.Integer()))
    op.create_check_constraint(
        op.f("ck_provider_budgets_positive_override"),
        "provider_budgets",
        "minute_override > 0 AND day_override > 0",
    )


def downgrade() -> None:
    op.drop_column("audit_events", "change")
    op.drop_constraint(
        op.f("ck_provider_budgets_positive_override"), "provider_budgets", type_="check"
    )
    op.drop_column("provider_budgets", "day_override")
    op.drop_column("provider_budgets", "minute_override")
    op.drop_constraint(op.f("ck_jobs_manual_retries"), "jobs", type_="check")
    op.drop_constraint("uq_jobs_admin_ref", "jobs", type_="unique")
    op.drop_column("jobs", "manual_retries")
    op.drop_column("jobs", "admin_ref")
