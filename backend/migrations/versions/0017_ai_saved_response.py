"""Mark an existing owned response as saved without copying evidence."""

import sqlalchemy as sa
from alembic import op

revision = "0017_ai_saved_response"
down_revision = "0016_ai_attachments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ai_runs", sa.Column("saved_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("ai_runs", "saved_at")
