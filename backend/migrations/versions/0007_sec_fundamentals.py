"""Permit SEC provenance on filings and financial facts only."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_sec_fundamentals"
down_revision: str | Sequence[str] | None = "0006_fixture_revalidation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SYNTHETIC = "feed_scope = 'synthetic' AND source_ref LIKE 'finfetch:synthetic:%'"
SEC = (
    "feed_scope = 'sec_edgar' AND source_ref ~ "
    "'^https://www[.]sec[.]gov/Archives/edgar/data/[0-9]{1,10}/[0-9]{18}/[A-Za-z0-9._-]+[.]html?$'"
)


def set_source(condition: str) -> None:
    for table in ("filings", "financial_facts"):
        name = op.f(f"ck_{table}_source")
        op.drop_constraint(name, table, type_="check")
        op.create_check_constraint(name, table, condition)


def upgrade() -> None:
    op.add_column("filings", sa.Column("sec_filing_date", sa.Date()))
    op.add_column("filings", sa.Column("sec_accepted_at", sa.DateTime(timezone=True)))
    op.create_check_constraint(
        op.f("ck_filings_sec_metadata"),
        "filings",
        "(feed_scope = 'sec_edgar' AND sec_filing_date IS NOT NULL "
        "AND sec_accepted_at IS NOT NULL AND sec_accepted_at <= published_at) OR "
        "(feed_scope = 'synthetic' AND sec_filing_date IS NULL AND sec_accepted_at IS NULL)",
    )
    set_source(f"({SYNTHETIC}) OR ({SEC})")


def downgrade() -> None:
    # PostgreSQL refuses the downgrade while any SEC observations remain.
    set_source(SYNTHETIC)
    op.drop_constraint(op.f("ck_filings_sec_metadata"), "filings", type_="check")
    op.drop_column("filings", "sec_accepted_at")
    op.drop_column("filings", "sec_filing_date")
