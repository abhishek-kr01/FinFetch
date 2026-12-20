"""Add bounded news metadata, validated associations and private bookmarks."""

import sqlalchemy as sa
from alembic import op

revision = "0011_news"
down_revision = "0010_watchlists"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "news",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("rights_version", sa.Integer(), nullable=False),
        sa.Column("storage_operation", sa.String(20), nullable=False),
        sa.Column("source_article_id", sa.String(500), nullable=True),
        sa.Column("canonical_url", sa.String(1000), nullable=False),
        sa.Column("headline", sa.String(500), nullable=False),
        sa.Column("publisher", sa.String(100), nullable=False),
        sa.Column("category", sa.String(40), nullable=False),
        sa.Column("sector", sa.String(40), nullable=True),
        sa.Column("published_date", sa.Date(), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_news")),
        sa.ForeignKeyConstraint(
            ["dataset_id", "rights_version", "storage_operation"],
            [
                "dataset_rights.dataset_id",
                "dataset_rights.version",
                "dataset_rights.operation",
            ],
        ),
        sa.CheckConstraint(
            "storage_operation = 'store'", name=op.f("ck_news_storage_operation")
        ),
        sa.UniqueConstraint("dataset_id", "canonical_url", name="uq_news_source_url"),
        sa.UniqueConstraint(
            "dataset_id", "source_article_id", name="uq_news_source_id"
        ),
    )
    op.create_index(
        "ix_news_publication",
        "news",
        ["dataset_id", "published_date", "published_at", "id"],
    )
    op.create_table(
        "news_instruments",
        sa.Column("news_id", sa.Uuid(), nullable=False),
        sa.Column("instrument_id", sa.Uuid(), nullable=False),
        sa.Column("association_basis", sa.String(40), nullable=False),
        sa.PrimaryKeyConstraint(
            "news_id", "instrument_id", name=op.f("pk_news_instruments")
        ),
        sa.ForeignKeyConstraint(["news_id"], ["news.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["instrument_id"], ["instruments.id"]),
    )
    op.create_table(
        "news_bookmarks",
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("news_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("owner_id", "news_id", name=op.f("pk_news_bookmarks")),
        sa.ForeignKeyConstraint(["owner_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["news_id"], ["news.id"], ondelete="CASCADE"),
    )
    op.create_table(
        "news_source_states",
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("invalid_items", sa.Integer(), server_default="0", nullable=False),
        sa.PrimaryKeyConstraint("dataset_id", name=op.f("pk_news_source_states")),
        sa.ForeignKeyConstraint(["dataset_id"], ["datasets.id"]),
    )


def downgrade() -> None:
    op.drop_table("news_source_states")
    op.drop_table("news_bookmarks")
    op.drop_table("news_instruments")
    op.drop_table("news")
