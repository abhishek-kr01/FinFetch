"""Store narrowly permissioned report and scheduled-event metadata."""

import sqlalchemy as sa
from alembic import op

revision = "0012_disclosures"
down_revision = "0011_news"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "report_metadata",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("rights_version", sa.Integer(), nullable=False),
        sa.Column("storage_operation", sa.String(20), nullable=False),
        sa.Column("source_id", sa.String(80), nullable=False),
        sa.Column("issuer_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(240), nullable=False),
        sa.Column("form", sa.String(32), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("period_end", sa.Date()),
        sa.Column("filing_date", sa.Date(), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True)),
        sa.Column("original_url", sa.String(1000)),
        sa.Column("amended", sa.Boolean(), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revalidated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_report_metadata")),
        sa.ForeignKeyConstraint(["issuer_id"], ["issuers.id"]),
        sa.ForeignKeyConstraint(
            ["dataset_id", "rights_version", "storage_operation"],
            [
                "dataset_rights.dataset_id",
                "dataset_rights.version",
                "dataset_rights.operation",
            ],
        ),
        sa.CheckConstraint(
            "storage_operation = 'store'",
            name=op.f("ck_report_metadata_storage_operation"),
        ),
        sa.CheckConstraint(
            "period_end IS NULL OR period_end <= filing_date",
            name=op.f("ck_report_metadata_chronology"),
        ),
        sa.UniqueConstraint(
            "dataset_id", "source_id", name="uq_report_metadata_source"
        ),
        sa.UniqueConstraint(
            "dataset_id", "original_url", name="uq_report_metadata_url"
        ),
    )
    op.create_index(
        "ix_report_metadata_date",
        "report_metadata",
        ["dataset_id", "filing_date", "id"],
    )
    op.create_table(
        "scheduled_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("rights_version", sa.Integer(), nullable=False),
        sa.Column("storage_operation", sa.String(20), nullable=False),
        sa.Column("source_id", sa.String(80), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("issuer_id", sa.Uuid()),
        sa.Column("instrument_id", sa.Uuid()),
        sa.Column("title", sa.String(240), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True)),
        sa.Column("zone", sa.String(40), nullable=False),
        sa.Column("publication_date", sa.Date()),
        sa.Column("original_url", sa.String(1000)),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revalidated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_scheduled_events")),
        sa.ForeignKeyConstraint(["issuer_id"], ["issuers.id"]),
        sa.ForeignKeyConstraint(["instrument_id"], ["instruments.id"]),
        sa.ForeignKeyConstraint(
            ["dataset_id", "rights_version", "storage_operation"],
            [
                "dataset_rights.dataset_id",
                "dataset_rights.version",
                "dataset_rights.operation",
            ],
        ),
        sa.CheckConstraint(
            "storage_operation = 'store'",
            name=op.f("ck_scheduled_events_storage_operation"),
        ),
        sa.CheckConstraint(
            "revision > 0 AND ends_on >= starts_on",
            name=op.f("ck_scheduled_events_event_dates"),
        ),
        sa.CheckConstraint(
            "status IN ('confirmed', 'tentative', 'changed', 'cancelled')",
            name=op.f("ck_scheduled_events_status"),
        ),
        sa.UniqueConstraint(
            "dataset_id", "source_id", "revision", name="uq_scheduled_event_revision"
        ),
    )
    op.create_index(
        "ix_scheduled_event_date", "scheduled_events", ["dataset_id", "starts_on", "id"]
    )


def downgrade() -> None:
    op.drop_table("scheduled_events")
    op.drop_table("report_metadata")
