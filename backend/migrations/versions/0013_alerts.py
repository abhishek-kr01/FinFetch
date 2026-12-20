"""Owned alert rules and idempotent in-app notifications."""

import sqlalchemy as sa
from alembic import op

revision = "0013_alerts"
down_revision = "0012_disclosures"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "alerts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "owner_id",
            sa.Uuid(),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "instrument_id", sa.Uuid(), sa.ForeignKey("instruments.id"), nullable=False
        ),
        sa.Column("market", sa.String(2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("direction", sa.String(8), nullable=False),
        sa.Column("threshold", sa.Numeric(28, 8), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_observation_id", sa.Uuid(), sa.ForeignKey("quotes.id")),
        sa.Column("last_evaluated_at", sa.DateTime(timezone=True)),
        sa.Column("last_triggered_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_alerts")),
        sa.UniqueConstraint(
            "owner_id",
            "instrument_id",
            "kind",
            "direction",
            "threshold",
            name="uq_alerts_owner_condition",
        ),
        sa.CheckConstraint(
            "market IN ('US', 'IN') AND currency IN ('USD', 'INR')",
            name=op.f("ck_alerts_market_currency"),
        ),
        sa.CheckConstraint(
            "kind IN ('price', 'movement') AND direction IN ('above', 'below')",
            name=op.f("ck_alerts_rule"),
        ),
        sa.CheckConstraint(
            "threshold > 0 AND version > 0", name=op.f("ck_alerts_threshold_version")
        ),
    )
    op.create_index(
        "ix_alerts_enabled_instrument", "alerts", ["enabled", "instrument_id"]
    )
    op.create_index("ix_alerts_owner", "alerts", ["owner_id"])
    op.create_table(
        "notifications",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "owner_id",
            sa.Uuid(),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "alert_id", sa.Uuid(), sa.ForeignKey("alerts.id", ondelete="SET NULL")
        ),
        sa.Column(
            "instrument_id", sa.Uuid(), sa.ForeignKey("instruments.id"), nullable=False
        ),
        sa.Column(
            "observation_id", sa.Uuid(), sa.ForeignKey("quotes.id"), nullable=False
        ),
        sa.Column("event_key", sa.String(140), nullable=False),
        sa.Column("market", sa.String(2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("direction", sa.String(8), nullable=False),
        sa.Column("threshold", sa.Numeric(28, 8), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notifications")),
        sa.UniqueConstraint(
            "owner_id", "event_key", name="uq_notifications_owner_event"
        ),
        sa.CheckConstraint(
            "kind IN ('price', 'movement') AND direction IN ('above', 'below')",
            name=op.f("ck_notifications_rule"),
        ),
        sa.CheckConstraint("threshold > 0", name=op.f("ck_notifications_threshold")),
    )
    op.create_index(
        "ix_notifications_owner_created",
        "notifications",
        ["owner_id", "created_at", "id"],
    )


def downgrade() -> None:
    op.drop_table("notifications")
    op.drop_table("alerts")
