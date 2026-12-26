"""Persist validated research context and tool result references."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0015_ai_tools"
down_revision = "0014_ai_conversations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "ai_messages", sa.Column("research_context", JSONB(none_as_null=True))
    )
    op.add_column("ai_runs", sa.Column("tool_result", JSONB(none_as_null=True)))


def downgrade() -> None:
    op.drop_column("ai_runs", "tool_result")
    op.drop_column("ai_messages", "research_context")
