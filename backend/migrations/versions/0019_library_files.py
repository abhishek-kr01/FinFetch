"""Retain explicit owner scope for reusable files without copying bytes."""

import sqlalchemy as sa
from alembic import op

revision = "0019_library_files"
down_revision = "0018_research_library"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ai_attachments", sa.Column("owner_id", sa.Uuid()))
    op.execute(
        sa.text(
            "UPDATE ai_attachments AS f SET owner_id = c.owner_id FROM ai_conversations AS c WHERE f.conversation_id = c.id"
        )
    )
    op.alter_column("ai_attachments", "owner_id", nullable=False)
    op.create_foreign_key(
        "ai_attachments_owner_id_fkey",
        "ai_attachments",
        "accounts",
        ["owner_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_ai_attachments_owner", "ai_attachments", ["owner_id"])
    op.create_unique_constraint(
        "uq_ai_conversations_id_owner", "ai_conversations", ["id", "owner_id"]
    )
    op.drop_constraint(
        "ai_attachments_conversation_id_fkey", "ai_attachments", type_="foreignkey"
    )
    op.alter_column("ai_attachments", "conversation_id", nullable=True)
    op.alter_column("ai_attachments", "expires_at", nullable=True)
    op.create_foreign_key(
        "fk_ai_attachments_conversation_owner",
        "ai_attachments",
        "ai_conversations",
        ["conversation_id", "owner_id"],
        ["id", "owner_id"],
        ondelete="CASCADE",
    )
    op.add_column(
        "ai_attachments",
        sa.Column("scope", sa.String(7), nullable=False, server_default="chat"),
    )
    op.add_column("ai_attachments", sa.Column("label", sa.String(120)))
    op.add_column(
        "ai_attachments",
        sa.Column(
            "original_available",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )
    op.execute(
        sa.text(
            "UPDATE ai_attachments SET original_available = false WHERE format IN ('png', 'jpg')"
        )
    )
    for name in ("created_at", "saved_at", "updated_at"):
        op.add_column("ai_attachments", sa.Column(name, sa.DateTime(timezone=True)))
    op.create_check_constraint(
        op.f("ck_ai_attachments_scope"),
        "ai_attachments",
        "(scope = 'chat' AND conversation_id IS NOT NULL AND expires_at IS NOT NULL AND saved_at IS NULL) OR (scope = 'library' AND conversation_id IS NULL AND expires_at IS NULL AND saved_at IS NOT NULL)",
    )


def downgrade() -> None:
    # A library file cannot safely be assigned to an arbitrary chat. Refuse
    # downgrade while reusable files exist instead of deleting them.
    op.alter_column("ai_attachments", "conversation_id", nullable=False)
    op.alter_column("ai_attachments", "expires_at", nullable=False)
    op.drop_constraint(op.f("ck_ai_attachments_scope"), "ai_attachments", type_="check")
    op.drop_constraint(
        "fk_ai_attachments_conversation_owner", "ai_attachments", type_="foreignkey"
    )
    op.create_foreign_key(
        "ai_attachments_conversation_id_fkey",
        "ai_attachments",
        "ai_conversations",
        ["conversation_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_constraint(
        "uq_ai_conversations_id_owner", "ai_conversations", type_="unique"
    )
    op.drop_constraint(
        "ai_attachments_owner_id_fkey", "ai_attachments", type_="foreignkey"
    )
    op.drop_index("ix_ai_attachments_owner", table_name="ai_attachments")
    for name in (
        "owner_id",
        "scope",
        "label",
        "original_available",
        "created_at",
        "saved_at",
        "updated_at",
    ):
        op.drop_column("ai_attachments", name)
