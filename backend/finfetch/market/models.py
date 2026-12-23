from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column

from finfetch.db import Base


class SavedScreenRecord(Base):
    __tablename__ = "saved_screens"
    __table_args__ = (
        UniqueConstraint("owner_id", "title", name="uq_saved_screens_owner_title"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE")
    )
    title: Mapped[str] = mapped_column(String(80))
    spec: Mapped[dict[str, object]] = mapped_column(JSONB)
    version: Mapped[int] = mapped_column(server_default="1")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class SavedComparisonRecord(Base):
    __tablename__ = "saved_comparisons"
    __table_args__ = (
        UniqueConstraint("owner_id", "title", name="uq_saved_comparisons_owner_title"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE")
    )
    title: Mapped[str] = mapped_column(String(80))
    spec: Mapped[dict[str, object]] = mapped_column(JSONB)
    version: Mapped[int] = mapped_column(server_default="1")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Market(Base):
    __tablename__ = "markets"
    __table_args__ = (
        CheckConstraint("code IN ('US', 'IN')", name="target_country"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency"),
    )

    code: Mapped[str] = mapped_column(String(2), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    currency: Mapped[str] = mapped_column(String(3))


class Exchange(Base):
    __tablename__ = "exchanges"
    __table_args__ = (
        UniqueConstraint("mic", "market_code", name="uq_exchanges_market"),
        CheckConstraint("mic ~ '^[A-Z0-9]{4}$'", name="mic"),
    )

    mic: Mapped[str] = mapped_column(String(4), primary_key=True)
    market_code: Mapped[str] = mapped_column(ForeignKey("markets.code"))
    name: Mapped[str] = mapped_column(String(80))
    timezone: Mapped[str] = mapped_column(String(64))
    calendar_id: Mapped[str] = mapped_column(String(32))


class Issuer(Base):
    __tablename__ = "issuers"
    __table_args__ = (
        UniqueConstraint("id", "mode", name="uq_issuers_mode"),
        CheckConstraint("mode IN ('synthetic', 'real')", name="mode"),
        CheckConstraint("domicile ~ '^[A-Z]{2}$'", name="domicile"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    mode: Mapped[str] = mapped_column(String(12))
    name: Mapped[str] = mapped_column(String(200))
    domicile: Mapped[str] = mapped_column(String(2))


class IssuerIdentifier(Base):
    __tablename__ = "issuer_identifiers"
    __table_args__ = (
        ForeignKeyConstraint(["issuer_id", "mode"], ["issuers.id", "issuers.mode"]),
        Index("ix_issuer_identifiers_issuer", "issuer_id"),
    )

    mode: Mapped[str] = mapped_column(String(12), primary_key=True)
    namespace: Mapped[str] = mapped_column(String(32), primary_key=True)
    value: Mapped[str] = mapped_column(String(80), primary_key=True)
    issuer_id: Mapped[UUID]


class Instrument(Base):
    __tablename__ = "instruments"
    __table_args__ = (
        ForeignKeyConstraint(["issuer_id", "mode"], ["issuers.id", "issuers.mode"]),
        UniqueConstraint("id", "exchange_mic", "mode", name="uq_instruments_listing"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency"),
        CheckConstraint("kind = 'equity'", name="kind"),
        Index("ix_instruments_issuer", "issuer_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    issuer_id: Mapped[UUID]
    exchange_mic: Mapped[str] = mapped_column(ForeignKey("exchanges.mic"))
    mode: Mapped[str] = mapped_column(String(12))
    currency: Mapped[str] = mapped_column(String(3))
    kind: Mapped[str] = mapped_column(String(16), default="equity")


class Watchlist(Base):
    __tablename__ = "watchlists"
    __table_args__ = (
        UniqueConstraint(
            "owner_id", "normalized_name", name="uq_watchlists_owner_name"
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(60))
    normalized_name: Mapped[str] = mapped_column(String(180))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class WatchlistItem(Base):
    __tablename__ = "watchlist_items"
    __table_args__ = (
        CheckConstraint("sort_order >= 0 AND sort_order < 50", name="sort_order"),
        Index("ix_watchlist_items_instrument", "instrument_id"),
    )

    watchlist_id: Mapped[UUID] = mapped_column(
        ForeignKey("watchlists.id", ondelete="CASCADE"), primary_key=True
    )
    instrument_id: Mapped[UUID] = mapped_column(
        ForeignKey("instruments.id"), primary_key=True
    )
    sort_order: Mapped[int]
    note: Mapped[str] = mapped_column(String(500), default="")


class InstrumentSymbol(Base):
    __tablename__ = "instrument_symbols"
    __table_args__ = (
        ForeignKeyConstraint(
            ["instrument_id", "exchange_mic", "mode"],
            ["instruments.id", "instruments.exchange_mic", "instruments.mode"],
        ),
        CheckConstraint("symbol ~ '^[A-Z0-9][A-Z0-9.&-]{0,31}$'", name="symbol"),
        CheckConstraint("valid_to IS NULL OR valid_to > valid_from", name="date_order"),
        CheckConstraint("rights_version > 0", name="rights_version"),
        CheckConstraint("length(trim(source_ref)) > 0", name="source_ref"),
        ExcludeConstraint(
            ("exchange_mic", "="),
            ("mode", "="),
            ("symbol", "="),
            (text("daterange(valid_from, valid_to, '[)')"), "&&"),
            name="ex_instrument_symbols_ticker_period",
        ),
        ExcludeConstraint(
            ("instrument_id", "="),
            (text("daterange(valid_from, valid_to, '[)')"), "&&"),
            name="ex_instrument_symbols_listing_period",
        ),
        Index("ix_instrument_symbols_lookup", "mode", "symbol", "valid_from"),
    )

    instrument_id: Mapped[UUID] = mapped_column(primary_key=True)
    valid_from: Mapped[date] = mapped_column(primary_key=True)
    valid_to: Mapped[date | None]
    exchange_mic: Mapped[str] = mapped_column(String(4))
    mode: Mapped[str] = mapped_column(String(12))
    symbol: Mapped[str] = mapped_column(String(32))
    dataset_id: Mapped[UUID] = mapped_column(ForeignKey("datasets.id"))
    rights_version: Mapped[int]
    source_ref: Mapped[str] = mapped_column(Text)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Provider(Base):
    __tablename__ = "providers"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    plan: Mapped[str] = mapped_column(String(80))
    enabled: Mapped[bool] = mapped_column(server_default=text("false"))


class Dataset(Base):
    __tablename__ = "datasets"
    __table_args__ = (
        UniqueConstraint("provider_key", "key", name="uq_datasets_provider_key"),
        ForeignKeyConstraint(
            ["exchange_mic", "market_code"], ["exchanges.mic", "exchanges.market_code"]
        ),
        CheckConstraint("rights_version > 0", name="rights_version"),
        CheckConstraint("length(trim(feed_scope)) > 0", name="feed_scope"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    provider_key: Mapped[str] = mapped_column(ForeignKey("providers.key"))
    key: Mapped[str] = mapped_column(String(64))
    capability: Mapped[str] = mapped_column(String(32))
    market_code: Mapped[str] = mapped_column(ForeignKey("markets.code"))
    exchange_mic: Mapped[str | None] = mapped_column(String(4))
    feed_scope: Mapped[str] = mapped_column(String(40))
    rights_version: Mapped[int] = mapped_column(server_default="1")
    enabled: Mapped[bool] = mapped_column(server_default=text("false"))


class DatasetRight(Base):
    __tablename__ = "dataset_rights"
    __table_args__ = (
        CheckConstraint("version > 0", name="version"),
        CheckConstraint(
            "operation IN ('fetch', 'store', 'cache', 'public_display', "
            "'private_display', 'export', 'derive', 'ai_process', 'ai_transfer')",
            name="operation",
        ),
        CheckConstraint(
            "decision IN ('allowed', 'denied', 'unknown')", name="decision"
        ),
        CheckConstraint("expires_at > reviewed_at", name="review_period"),
        CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= reviewed_at", name="revocation"
        ),
        CheckConstraint("retention_seconds > 0", name="retention"),
        CheckConstraint(
            "decision <> 'allowed' OR (length(trim(evidence_ref)) > 0 AND "
            "length(trim(reviewer)) > 0 AND length(trim(terms_version)) > 0 AND "
            "(operation NOT IN ('store', 'cache') OR retention_seconds IS NOT NULL))",
            name="allowed_evidence",
        ),
    )

    dataset_id: Mapped[UUID] = mapped_column(
        ForeignKey("datasets.id"), primary_key=True
    )
    version: Mapped[int] = mapped_column(primary_key=True)
    operation: Mapped[str] = mapped_column(String(20), primary_key=True)
    decision: Mapped[str] = mapped_column(String(12))
    evidence_ref: Mapped[str] = mapped_column(Text)
    terms_version: Mapped[str] = mapped_column(String(64))
    reviewer: Mapped[str] = mapped_column(String(80))
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retention_seconds: Mapped[int | None]
    attribution: Mapped[str | None] = mapped_column(Text)


class ProviderBudget(Base):
    __tablename__ = "provider_budgets"
    __table_args__ = (
        CheckConstraint("minute_used >= 0 AND day_used >= 0", name="nonnegative"),
        CheckConstraint(
            "minute_override > 0 AND day_override > 0", name="positive_override"
        ),
    )

    provider_key: Mapped[str] = mapped_column(
        ForeignKey("providers.key"), primary_key=True
    )
    minute_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    minute_used: Mapped[int]
    day_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    day_used: Mapped[int]
    blocked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    minute_override: Mapped[int | None]
    day_override: Mapped[int | None]


class NewsItem(Base):
    __tablename__ = "news"
    __table_args__ = (
        UniqueConstraint("dataset_id", "canonical_url", name="uq_news_source_url"),
        UniqueConstraint("dataset_id", "source_article_id", name="uq_news_source_id"),
        ForeignKeyConstraint(
            ["dataset_id", "rights_version", "storage_operation"],
            [
                "dataset_rights.dataset_id",
                "dataset_rights.version",
                "dataset_rights.operation",
            ],
        ),
        CheckConstraint("storage_operation = 'store'", name="storage_operation"),
        Index(
            "ix_news_publication", "dataset_id", "published_date", "published_at", "id"
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    dataset_id: Mapped[UUID]
    rights_version: Mapped[int]
    storage_operation: Mapped[str] = mapped_column(String(20), default="store")
    source_article_id: Mapped[str | None] = mapped_column(String(500))
    canonical_url: Mapped[str] = mapped_column(String(1000))
    headline: Mapped[str] = mapped_column(String(500))
    publisher: Mapped[str] = mapped_column(String(100))
    category: Mapped[str] = mapped_column(String(40))
    sector: Mapped[str | None] = mapped_column(String(40))
    published_date: Mapped[date]
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class NewsInstrument(Base):
    __tablename__ = "news_instruments"
    news_id: Mapped[UUID] = mapped_column(
        ForeignKey("news.id", ondelete="CASCADE"), primary_key=True
    )
    instrument_id: Mapped[UUID] = mapped_column(
        ForeignKey("instruments.id"), primary_key=True
    )
    association_basis: Mapped[str] = mapped_column(String(40))


class NewsBookmark(Base):
    __tablename__ = "news_bookmarks"
    owner_id: Mapped[UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    # Keep the opaque saved reference when its licensed source content expires.
    news_id: Mapped[UUID] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class NewsSourceState(Base):
    __tablename__ = "news_source_states"
    dataset_id: Mapped[UUID] = mapped_column(
        ForeignKey("datasets.id"), primary_key=True
    )
    last_success_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    invalid_items: Mapped[int] = mapped_column(server_default="0")


class ReportMetadata(Base):
    __tablename__ = "report_metadata"
    __table_args__ = (
        UniqueConstraint("dataset_id", "source_id", name="uq_report_metadata_source"),
        UniqueConstraint("dataset_id", "original_url", name="uq_report_metadata_url"),
        ForeignKeyConstraint(
            ["dataset_id", "rights_version", "storage_operation"],
            [
                "dataset_rights.dataset_id",
                "dataset_rights.version",
                "dataset_rights.operation",
            ],
        ),
        CheckConstraint("storage_operation = 'store'", name="storage_operation"),
        CheckConstraint(
            "period_end IS NULL OR period_end <= filing_date", name="chronology"
        ),
        Index("ix_report_metadata_date", "dataset_id", "filing_date", "id"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    dataset_id: Mapped[UUID]
    rights_version: Mapped[int]
    storage_operation: Mapped[str] = mapped_column(String(20), default="store")
    source_id: Mapped[str] = mapped_column(String(80))
    issuer_id: Mapped[UUID] = mapped_column(ForeignKey("issuers.id"))
    title: Mapped[str] = mapped_column(String(240))
    form: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(32))
    period_end: Mapped[date | None]
    filing_date: Mapped[date]
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    original_url: Mapped[str | None] = mapped_column(String(1000))
    amended: Mapped[bool]
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revalidated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ScheduledEvent(Base):
    __tablename__ = "scheduled_events"
    __table_args__ = (
        UniqueConstraint(
            "dataset_id", "source_id", "revision", name="uq_scheduled_event_revision"
        ),
        ForeignKeyConstraint(
            ["dataset_id", "rights_version", "storage_operation"],
            [
                "dataset_rights.dataset_id",
                "dataset_rights.version",
                "dataset_rights.operation",
            ],
        ),
        CheckConstraint("storage_operation = 'store'", name="storage_operation"),
        CheckConstraint("revision > 0 AND ends_on >= starts_on", name="event_dates"),
        CheckConstraint(
            "status IN ('confirmed', 'tentative', 'changed', 'cancelled')",
            name="status",
        ),
        Index("ix_scheduled_event_date", "dataset_id", "starts_on", "id"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    dataset_id: Mapped[UUID]
    rights_version: Mapped[int]
    storage_operation: Mapped[str] = mapped_column(String(20), default="store")
    source_id: Mapped[str] = mapped_column(String(80))
    revision: Mapped[int]
    issuer_id: Mapped[UUID | None] = mapped_column(ForeignKey("issuers.id"))
    instrument_id: Mapped[UUID | None] = mapped_column(ForeignKey("instruments.id"))
    title: Mapped[str] = mapped_column(String(240))
    kind: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16))
    starts_on: Mapped[date]
    ends_on: Mapped[date]
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    zone: Mapped[str] = mapped_column(String(40))
    publication_date: Mapped[date | None]
    original_url: Mapped[str | None] = mapped_column(String(1000))
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revalidated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (
        UniqueConstraint(
            "owner_id",
            "instrument_id",
            "kind",
            "direction",
            "threshold",
            name="uq_alerts_owner_condition",
        ),
        CheckConstraint(
            "market IN ('US', 'IN') AND currency IN ('USD', 'INR')",
            name="market_currency",
        ),
        CheckConstraint(
            "kind IN ('price', 'movement') AND direction IN ('above', 'below')",
            name="rule",
        ),
        CheckConstraint("threshold > 0 AND version > 0", name="threshold_version"),
        Index("ix_alerts_enabled_instrument", "enabled", "instrument_id"),
        Index("ix_alerts_owner", "owner_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE")
    )
    instrument_id: Mapped[UUID] = mapped_column(ForeignKey("instruments.id"))
    market: Mapped[str] = mapped_column(String(2))
    currency: Mapped[str] = mapped_column(String(3))
    kind: Mapped[str] = mapped_column(String(16))
    direction: Mapped[str] = mapped_column(String(8))
    threshold: Mapped[Decimal] = mapped_column(Numeric(28, 8))
    enabled: Mapped[bool] = mapped_column(default=True)
    version: Mapped[int] = mapped_column(default=1)
    activated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_observation_id: Mapped[UUID | None] = mapped_column(ForeignKey("quotes.id"))
    last_evaluated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_triggered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AlertNotification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        UniqueConstraint("owner_id", "event_key", name="uq_notifications_owner_event"),
        CheckConstraint(
            "kind IN ('price', 'movement') AND direction IN ('above', 'below')",
            name="rule",
        ),
        CheckConstraint("threshold > 0", name="threshold"),
        Index("ix_notifications_owner_created", "owner_id", "created_at", "id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE")
    )
    alert_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("alerts.id", ondelete="SET NULL")
    )
    instrument_id: Mapped[UUID] = mapped_column(ForeignKey("instruments.id"))
    observation_id: Mapped[UUID] = mapped_column(ForeignKey("quotes.id"))
    event_key: Mapped[str] = mapped_column(String(140))
    market: Mapped[str] = mapped_column(String(2))
    currency: Mapped[str] = mapped_column(String(3))
    kind: Mapped[str] = mapped_column(String(16))
    direction: Mapped[str] = mapped_column(String(8))
    threshold: Mapped[Decimal] = mapped_column(Numeric(28, 8))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
