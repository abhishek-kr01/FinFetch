"""Add ingestion lease fencing and shared provider budgets."""

import sqlalchemy as sa
from alembic import op

revision = "0004_market_ingestion"
down_revision = "0003_market_catalog"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("lease_token", sa.Uuid(), nullable=True))
    op.add_column("jobs", sa.Column("failure_code", sa.String(40), nullable=True))
    op.create_index(
        "ix_jobs_kind_state_lease", "jobs", ["kind", "state", "lease_until"]
    )
    op.create_table(
        "provider_budgets",
        sa.Column("provider_key", sa.String(40), nullable=False),
        sa.Column("minute_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("minute_used", sa.Integer(), nullable=False),
        sa.Column("day_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("day_used", sa.Integer(), nullable=False),
        sa.Column("blocked_until", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "minute_used >= 0 AND day_used >= 0",
            name=op.f("ck_provider_budgets_nonnegative"),
        ),
        sa.ForeignKeyConstraint(["provider_key"], ["providers.key"]),
        sa.PrimaryKeyConstraint("provider_key", name=op.f("pk_provider_budgets")),
    )


def downgrade() -> None:
    op.drop_table("provider_budgets")
    op.drop_index("ix_jobs_kind_state_lease", table_name="jobs")
    op.drop_column("jobs", "failure_code")
    op.drop_column("jobs", "lease_token")
