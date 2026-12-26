"""Persist default-deny administrator roles and minimal operational records."""

import sqlalchemy as sa
from alembic import op

revision = "0020_internal_admin"
down_revision = "0019_library_files"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "accounts",
        sa.Column("role", sa.String(5), nullable=False, server_default="USER"),
    )
    op.create_check_constraint(
        op.f("ck_accounts_role"), "accounts", "role IN ('USER', 'ADMIN')"
    )
    op.create_table(
        "audit_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "actor_id", sa.Uuid(), sa.ForeignKey("accounts.id", ondelete="SET NULL")
        ),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("target_kind", sa.String(16), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.String(32), nullable=False),
        sa.Column("request_id", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_audit_events_created", "audit_events", ["created_at", "id"])
    op.create_table(
        "product_feedback",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "owner_id",
            sa.Uuid(),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("category", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_product_feedback_created", "product_feedback", ["created_at", "id"]
    )
    op.create_index("ix_product_feedback_owner_id", "product_feedback", ["owner_id"])


def downgrade() -> None:
    op.drop_table("product_feedback")
    op.drop_table("audit_events")
    op.drop_constraint(op.f("ck_accounts_role"), "accounts", type_="check")
    op.drop_column("accounts", "role")
