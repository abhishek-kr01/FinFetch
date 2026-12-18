"""Preserve initial retrieval while allowing authorized fixture revalidation."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_fixture_revalidation"
down_revision: str | Sequence[str] | None = "0005_financial_observations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = (
    "quotes",
    "candles",
    "filings",
    "financial_facts",
    "corporate_actions",
    "metric_snapshots",
)


def upgrade() -> None:
    for table in TABLES:
        op.add_column(table, sa.Column("revalidated_at", sa.DateTime(timezone=True)))
        op.create_check_constraint(
            op.f(f"ck_{table}_revalidation"), table, "revalidated_at >= retrieved_at"
        )


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_constraint(op.f(f"ck_{table}_revalidation"), table, type_="check")
        op.drop_column(table, "revalidated_at")
