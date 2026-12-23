"""Private notes, report references and saved-item labels."""

import sqlalchemy as sa
from alembic import op

revision = "0018_research_library"
down_revision = "0017_ai_saved_response"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(
        "news_bookmarks_news_id_fkey", "news_bookmarks", type_="foreignkey"
    )
    for table in ("saved_screens", "saved_comparisons"):
        op.add_column(table, sa.Column("updated_at", sa.DateTime(timezone=True)))
        op.execute(sa.text(f"UPDATE {table} SET updated_at = created_at"))
        op.alter_column(
            table, "updated_at", nullable=False, server_default=sa.func.now()
        )
    op.add_column("ai_runs", sa.Column("saved_title", sa.String(120)))
    op.add_column("ai_runs", sa.Column("saved_updated_at", sa.DateTime(timezone=True)))
    op.create_table(
        "research_notes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "owner_id",
            sa.Uuid(),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_research_notes_owner_id", "research_notes", ["owner_id"])
    op.create_table(
        "report_bookmarks",
        sa.Column(
            "owner_id",
            sa.Uuid(),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "report_id",
            sa.Uuid(),
            primary_key=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )


def downgrade() -> None:
    # Refuse a downgrade with unavailable news references instead of deleting
    # saved user choices implicitly. Migration tests exercise an empty schema.
    op.create_foreign_key(
        "news_bookmarks_news_id_fkey",
        "news_bookmarks",
        "news",
        ["news_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_table("report_bookmarks")
    op.drop_table("research_notes")
    op.drop_column("ai_runs", "saved_title")
    op.drop_column("ai_runs", "saved_updated_at")
    for table in ("saved_screens", "saved_comparisons"):
        op.drop_column(table, "updated_at")
