"""Add private watchlists and unique ordered instrument membership."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010_watchlists"
down_revision: str | Sequence[str] | None = "0009_saved_comparisons"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "watchlists",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("normalized_name", sa.String(180), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_watchlists")),
        sa.ForeignKeyConstraint(["owner_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.UniqueConstraint(
            "owner_id", "normalized_name", name="uq_watchlists_owner_name"
        ),
    )
    op.create_table(
        "watchlist_items",
        sa.Column("watchlist_id", sa.Uuid(), nullable=False),
        sa.Column("instrument_id", sa.Uuid(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("note", sa.String(500), nullable=False),
        sa.PrimaryKeyConstraint(
            "watchlist_id", "instrument_id", name=op.f("pk_watchlist_items")
        ),
        sa.ForeignKeyConstraint(
            ["watchlist_id"], ["watchlists.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["instrument_id"], ["instruments.id"]),
        sa.CheckConstraint(
            "sort_order >= 0 AND sort_order < 50",
            name=op.f("ck_watchlist_items_sort_order"),
        ),
    )
    op.create_index(
        "ix_watchlist_items_instrument", "watchlist_items", ["instrument_id"]
    )


def downgrade() -> None:
    op.drop_table("watchlist_items")
    op.drop_table("watchlists")
