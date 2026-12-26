"""Create the market catalog and versioned dataset permissions."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_market_catalog"
down_revision: str | Sequence[str] | None = "0002_identity"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Serialize overlapping ticker periods in PostgreSQL, including concurrent writes.
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    op.create_table(
        "issuers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("mode", sa.String(length=12), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("domicile", sa.String(length=2), nullable=False),
        sa.CheckConstraint("domicile ~ '^[A-Z]{2}$'", name=op.f("ck_issuers_domicile")),
        sa.CheckConstraint(
            "mode IN ('synthetic', 'real')", name=op.f("ck_issuers_mode")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_issuers")),
        sa.UniqueConstraint("id", "mode", name="uq_issuers_mode"),
    )
    op.create_table(
        "markets",
        sa.Column("code", sa.String(length=2), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.CheckConstraint(
            "code IN ('US', 'IN')", name=op.f("ck_markets_target_country")
        ),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name=op.f("ck_markets_currency")),
        sa.PrimaryKeyConstraint("code", name=op.f("pk_markets")),
    )
    op.create_table(
        "providers",
        sa.Column("key", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("plan", sa.String(length=80), nullable=False),
        sa.Column(
            "enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.PrimaryKeyConstraint("key", name=op.f("pk_providers")),
    )
    op.create_table(
        "exchanges",
        sa.Column("mic", sa.String(length=4), nullable=False),
        sa.Column("market_code", sa.String(length=2), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("calendar_id", sa.String(length=32), nullable=False),
        sa.CheckConstraint("mic ~ '^[A-Z0-9]{4}$'", name=op.f("ck_exchanges_mic")),
        sa.ForeignKeyConstraint(
            ["market_code"],
            ["markets.code"],
        ),
        sa.PrimaryKeyConstraint("mic", name=op.f("pk_exchanges")),
        sa.UniqueConstraint("mic", "market_code", name="uq_exchanges_market"),
    )
    op.create_table(
        "issuer_identifiers",
        sa.Column("mode", sa.String(length=12), nullable=False),
        sa.Column("namespace", sa.String(length=32), nullable=False),
        sa.Column("value", sa.String(length=80), nullable=False),
        sa.Column("issuer_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["issuer_id", "mode"],
            ["issuers.id", "issuers.mode"],
        ),
        sa.PrimaryKeyConstraint(
            "mode", "namespace", "value", name=op.f("pk_issuer_identifiers")
        ),
    )
    op.create_index(
        "ix_issuer_identifiers_issuer",
        "issuer_identifiers",
        ["issuer_id"],
        unique=False,
    )
    op.create_table(
        "datasets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("provider_key", sa.String(length=40), nullable=False),
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("capability", sa.String(length=32), nullable=False),
        sa.Column("market_code", sa.String(length=2), nullable=False),
        sa.Column("exchange_mic", sa.String(length=4), nullable=True),
        sa.Column("feed_scope", sa.String(length=40), nullable=False),
        sa.Column("rights_version", sa.Integer(), server_default="1", nullable=False),
        sa.Column(
            "enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.CheckConstraint(
            "length(trim(feed_scope)) > 0", name=op.f("ck_datasets_feed_scope")
        ),
        sa.CheckConstraint(
            "rights_version > 0", name=op.f("ck_datasets_rights_version")
        ),
        sa.ForeignKeyConstraint(
            ["exchange_mic", "market_code"],
            ["exchanges.mic", "exchanges.market_code"],
        ),
        sa.ForeignKeyConstraint(
            ["market_code"],
            ["markets.code"],
        ),
        sa.ForeignKeyConstraint(
            ["provider_key"],
            ["providers.key"],
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_datasets")),
        sa.UniqueConstraint("provider_key", "key", name="uq_datasets_provider_key"),
    )
    op.create_table(
        "instruments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("issuer_id", sa.Uuid(), nullable=False),
        sa.Column("exchange_mic", sa.String(length=4), nullable=False),
        sa.Column("mode", sa.String(length=12), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.CheckConstraint(
            "currency ~ '^[A-Z]{3}$'", name=op.f("ck_instruments_currency")
        ),
        sa.CheckConstraint("kind = 'equity'", name=op.f("ck_instruments_kind")),
        sa.ForeignKeyConstraint(
            ["exchange_mic"],
            ["exchanges.mic"],
        ),
        sa.ForeignKeyConstraint(
            ["issuer_id", "mode"],
            ["issuers.id", "issuers.mode"],
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_instruments")),
        sa.UniqueConstraint(
            "id", "exchange_mic", "mode", name="uq_instruments_listing"
        ),
    )
    op.create_index("ix_instruments_issuer", "instruments", ["issuer_id"], unique=False)
    op.create_table(
        "dataset_rights",
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("operation", sa.String(length=20), nullable=False),
        sa.Column("decision", sa.String(length=12), nullable=False),
        sa.Column("evidence_ref", sa.Text(), nullable=False),
        sa.Column("terms_version", sa.String(length=64), nullable=False),
        sa.Column("reviewer", sa.String(length=80), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retention_seconds", sa.Integer(), nullable=True),
        sa.Column("attribution", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "decision <> 'allowed' OR (length(trim(evidence_ref)) > 0 AND length(trim(reviewer)) > 0 AND length(trim(terms_version)) > 0 AND (operation NOT IN ('store', 'cache') OR retention_seconds IS NOT NULL))",
            name=op.f("ck_dataset_rights_allowed_evidence"),
        ),
        sa.CheckConstraint(
            "decision IN ('allowed', 'denied', 'unknown')",
            name=op.f("ck_dataset_rights_decision"),
        ),
        sa.CheckConstraint(
            "operation IN ('fetch', 'store', 'cache', 'public_display', 'private_display', 'export', 'derive', 'ai_process', 'ai_transfer')",
            name=op.f("ck_dataset_rights_operation"),
        ),
        sa.CheckConstraint(
            "expires_at > reviewed_at", name=op.f("ck_dataset_rights_review_period")
        ),
        sa.CheckConstraint(
            "retention_seconds > 0", name=op.f("ck_dataset_rights_retention")
        ),
        sa.CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= reviewed_at",
            name=op.f("ck_dataset_rights_revocation"),
        ),
        sa.CheckConstraint("version > 0", name=op.f("ck_dataset_rights_version")),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["datasets.id"],
        ),
        sa.PrimaryKeyConstraint(
            "dataset_id", "version", "operation", name=op.f("pk_dataset_rights")
        ),
    )
    op.create_table(
        "instrument_symbols",
        sa.Column("instrument_id", sa.Uuid(), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("exchange_mic", sa.String(length=4), nullable=False),
        sa.Column("mode", sa.String(length=12), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column("rights_version", sa.Integer(), nullable=False),
        sa.Column("source_ref", sa.Text(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        postgresql.ExcludeConstraint(
            (sa.column("exchange_mic"), "="),
            (sa.column("mode"), "="),
            (sa.column("symbol"), "="),
            (sa.text("daterange(valid_from, valid_to, '[)')"), "&&"),
            using="gist",
            name="ex_instrument_symbols_ticker_period",
        ),
        postgresql.ExcludeConstraint(
            (sa.column("instrument_id"), "="),
            (sa.text("daterange(valid_from, valid_to, '[)')"), "&&"),
            using="gist",
            name="ex_instrument_symbols_listing_period",
        ),
        sa.CheckConstraint(
            "symbol ~ '^[A-Z0-9][A-Z0-9.&-]{0,31}$'",
            name=op.f("ck_instrument_symbols_symbol"),
        ),
        sa.CheckConstraint(
            "rights_version > 0", name=op.f("ck_instrument_symbols_rights_version")
        ),
        sa.CheckConstraint(
            "length(trim(source_ref)) > 0",
            name=op.f("ck_instrument_symbols_source_ref"),
        ),
        sa.CheckConstraint(
            "valid_to IS NULL OR valid_to > valid_from",
            name=op.f("ck_instrument_symbols_date_order"),
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["datasets.id"],
        ),
        sa.ForeignKeyConstraint(
            ["instrument_id", "exchange_mic", "mode"],
            ["instruments.id", "instruments.exchange_mic", "instruments.mode"],
        ),
        sa.PrimaryKeyConstraint(
            "instrument_id", "valid_from", name=op.f("pk_instrument_symbols")
        ),
    )
    op.create_index(
        "ix_instrument_symbols_lookup",
        "instrument_symbols",
        ["mode", "symbol", "valid_from"],
        unique=False,
    )


def downgrade() -> None:
    # Retain the shared extension in case it was already installed for other tables.
    op.drop_index("ix_instrument_symbols_lookup", table_name="instrument_symbols")
    op.drop_table("instrument_symbols")
    op.drop_table("dataset_rights")
    op.drop_index("ix_instruments_issuer", table_name="instruments")
    op.drop_table("instruments")
    op.drop_table("datasets")
    op.drop_index("ix_issuer_identifiers_issuer", table_name="issuer_identifiers")
    op.drop_table("issuer_identifiers")
    op.drop_table("exchanges")
    op.drop_table("providers")
    op.drop_table("markets")
    op.drop_table("issuers")
