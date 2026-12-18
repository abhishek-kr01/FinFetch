from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB

from finfetch.db import Base

SYNTHETIC_SOURCE = "feed_scope = 'synthetic' AND source_ref LIKE 'finfetch:synthetic:%'"
FILING_SOURCE = (
    f"({SYNTHETIC_SOURCE}) OR "
    "(feed_scope = 'sec_edgar' AND source_ref ~ "
    "'^https://www[.]sec[.]gov/Archives/edgar/data/[0-9]{1,10}/[0-9]{18}/[A-Za-z0-9._-]+[.]html?$')"
)


def observation_columns() -> tuple[Column[object], ...]:
    return (
        Column("id", Uuid, primary_key=True),
        Column("dataset_id", ForeignKey("datasets.id"), nullable=False),
        Column("rights_version", Integer, nullable=False),
        Column("feed_scope", String(40), nullable=False),
        Column("source_ref", Text, nullable=False),
        Column("published_at", DateTime(timezone=True), nullable=False),
        Column("retrieved_at", DateTime(timezone=True), nullable=False),
        Column("revalidated_at", DateTime(timezone=True)),
        Column("revision", Integer, nullable=False),
        Column("fingerprint", String(64), nullable=False),
    )


def observation_table(
    name: str, *fields: Column[object] | CheckConstraint | UniqueConstraint
) -> Table:
    return Table(
        name,
        Base.metadata,
        *observation_columns(),
        *fields,
        CheckConstraint("revision > 0 AND rights_version > 0", name="version"),
        CheckConstraint("published_at <= retrieved_at", name="chronology"),
        CheckConstraint("revalidated_at >= retrieved_at", name="revalidation"),
        CheckConstraint(
            FILING_SOURCE
            if name in ("filings", "financial_facts")
            else SYNTHETIC_SOURCE,
            name="source",
        ),
    )


sessions = Table(
    "trading_sessions",
    Base.metadata,
    Column("exchange_mic", ForeignKey("exchanges.mic"), primary_key=True),
    Column("trading_date", Date, primary_key=True),
    Column("opens_at", DateTime(timezone=True)),
    Column("closes_at", DateTime(timezone=True)),
    Column("source_ref", Text, nullable=False),
    CheckConstraint(
        "(opens_at IS NULL AND closes_at IS NULL) OR (opens_at IS NOT NULL AND closes_at IS NOT NULL AND opens_at < closes_at)",
        name="session",
    ),
)

quotes = observation_table(
    "quotes",
    Column("instrument_id", ForeignKey("instruments.id"), nullable=False),
    Column("as_of", DateTime(timezone=True), nullable=False),
    Column("trading_date", Date, nullable=False),
    Column("currency", String(3), nullable=False),
    Column("price", Numeric(28, 8), nullable=False),
    CheckConstraint("price > 0 AND as_of <= published_at", name="quote"),
    UniqueConstraint(
        "dataset_id", "instrument_id", "as_of", "revision", name="uq_quote_revision"
    ),
)

candles = observation_table(
    "candles",
    Column("instrument_id", ForeignKey("instruments.id"), nullable=False),
    Column("trading_date", Date, nullable=False),
    Column("starts_at", DateTime(timezone=True), nullable=False),
    Column("ends_at", DateTime(timezone=True), nullable=False),
    Column("interval", String(4), nullable=False),
    Column("adjustment", String(16), nullable=False),
    Column("currency", String(3), nullable=False),
    Column("open", Numeric(28, 8), nullable=False),
    Column("high", Numeric(28, 8), nullable=False),
    Column("low", Numeric(28, 8), nullable=False),
    Column("close", Numeric(28, 8), nullable=False),
    Column("volume", BigInteger),
    CheckConstraint(
        "starts_at < ends_at AND ends_at <= published_at AND interval = '1d'",
        name="window",
    ),
    CheckConstraint(
        "low > 0 AND low <= LEAST(open, close) AND high >= GREATEST(open, close) AND volume >= 0",
        name="ohlcv",
    ),
    CheckConstraint(
        "adjustment IN ('raw', 'split_adjusted', 'total_return')", name="adjustment"
    ),
    UniqueConstraint(
        "dataset_id",
        "instrument_id",
        "interval",
        "trading_date",
        "adjustment",
        "revision",
        name="uq_candle_revision",
    ),
)
Index(
    "ix_candles_instrument_interval_date",
    candles.c.instrument_id,
    candles.c.interval,
    candles.c.trading_date.desc(),
)

filings = observation_table(
    "filings",
    Column("issuer_id", ForeignKey("issuers.id"), nullable=False),
    Column("accession", String(64), nullable=False),
    Column("form", String(64), nullable=False),
    Column("period_end", Date, nullable=False),
    Column("amended_filing_id", ForeignKey("filings.id")),
    Column("sec_filing_date", Date),
    Column("sec_accepted_at", DateTime(timezone=True)),
    CheckConstraint(
        "(feed_scope = 'sec_edgar' AND sec_filing_date IS NOT NULL "
        "AND sec_accepted_at IS NOT NULL AND sec_accepted_at <= published_at) OR "
        "(feed_scope = 'synthetic' AND sec_filing_date IS NULL AND sec_accepted_at IS NULL)",
        name="sec_metadata",
    ),
    UniqueConstraint("dataset_id", "accession", "revision", name="uq_filing_revision"),
)

facts = observation_table(
    "financial_facts",
    Column("issuer_id", ForeignKey("issuers.id"), nullable=False),
    Column("filing_id", ForeignKey("filings.id"), nullable=False),
    Column("concept", String(64), nullable=False),
    Column("period", String(16), nullable=False),
    Column("period_start", Date),
    Column("period_end", Date, nullable=False),
    Column("fiscal_year", Integer, nullable=False),
    Column("fiscal_quarter", Integer),
    Column("basis", String(12), nullable=False),
    Column("dimensions", JSONB, nullable=False),
    Column("unit", String(24), nullable=False),
    Column("currency", String(3)),
    Column("value", Numeric(28, 8), nullable=False),
    Column("fact_key", String(64), nullable=False),
    CheckConstraint(
        "(period_start IS NULL) = (period = 'instant') AND (period_start IS NULL OR period_start <= period_end)",
        name="period",
    ),
    CheckConstraint(
        "(currency IS NOT NULL) = (unit IN ('currency', 'currency_per_share'))",
        name="unit",
    ),
    UniqueConstraint(
        "filing_id", "fact_key", "revision", name="uq_financial_fact_revision"
    ),
)
Index(
    "ix_financial_facts_point_in_time",
    facts.c.issuer_id,
    facts.c.concept,
    facts.c.period_end,
    facts.c.published_at.desc(),
)

actions = observation_table(
    "corporate_actions",
    Column("instrument_id", ForeignKey("instruments.id"), nullable=False),
    Column("event_id", String(64), nullable=False),
    Column("kind", String(16), nullable=False),
    Column("ex_date", Date, nullable=False),
    Column("effective_date", Date, nullable=False),
    Column("factor_or_amount", Numeric(28, 8), nullable=False),
    Column("currency", String(3)),
    CheckConstraint(
        "factor_or_amount > 0 AND ((kind = 'split' AND currency IS NULL) OR (kind = 'cash_dividend' AND currency IS NOT NULL))",
        name="action",
    ),
    UniqueConstraint(
        "dataset_id", "event_id", "revision", name="uq_corporate_action_revision"
    ),
)

metrics = observation_table(
    "metric_snapshots",
    Column("issuer_id", ForeignKey("issuers.id"), nullable=False),
    Column("code", String(64), nullable=False),
    Column("period_end", Date, nullable=False),
    Column("formula_version", String(64), nullable=False),
    Column("status", String(12), nullable=False),
    Column("value", Numeric(28, 8)),
    Column("unit", String(24), nullable=False),
    Column("currency", String(3)),
    Column("input_fact_id", ForeignKey("financial_facts.id")),
    CheckConstraint(
        "(status = 'available' AND value IS NOT NULL AND input_fact_id IS NOT NULL) OR (status = 'unavailable' AND value IS NULL)",
        name="status",
    ),
    UniqueConstraint(
        "dataset_id",
        "issuer_id",
        "code",
        "period_end",
        "formula_version",
        "published_at",
        "revision",
        name="uq_metric_snapshot_revision",
    ),
)
