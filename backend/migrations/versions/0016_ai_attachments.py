"""Add scoped synthetic attachments and immutable message selections."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0016_ai_attachments"
down_revision = "0015_ai_tools"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ai_messages", sa.Column("attachment_refs", JSONB(none_as_null=True)))
    op.create_table(
        "ai_attachments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("filename", sa.String(120), nullable=False),
        sa.Column("format", sa.String(4), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("details", JSONB(), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "size_bytes > 0 AND size_bytes <= 3145728",
            name=op.f("ck_ai_attachments_size"),
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["ai_conversations.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_attachments")),
    )
    op.create_index(
        "ix_ai_attachments_conversation", "ai_attachments", ["conversation_id"]
    )
    op.create_index("ix_ai_attachments_expiry", "ai_attachments", ["expires_at"])


def downgrade() -> None:
    op.drop_table("ai_attachments")
    op.drop_column("ai_messages", "attachment_refs")
