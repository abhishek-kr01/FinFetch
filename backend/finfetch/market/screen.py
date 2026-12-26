"""Bounded screening against the permissioned synthetic research snapshot."""

from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from hmac import compare_digest, digest
from typing import Any
from uuid import UUID

from sqlalchemy import Numeric, and_, case, cast, func, literal, or_, select
from sqlalchemy.dialects.postgresql import aggregate_order_by, distinct_on
from sqlalchemy.sql.selectable import CTE

from finfetch.market import financial_tables as tables
from finfetch.market.calculations import net_margin
from finfetch.market.research import Research, RightsWindow
from finfetch.market.research_contracts import InstrumentView, ObservationSource
from finfetch.market.screen_contracts import ScreenRequest, ScreenResults, ScreenRow


class InvalidScreenCursor(ValueError):
    pass


def annual_snapshot(
    research: Research,
    rights: RightsWindow,
    listings: CTE,
    as_of: datetime,
    derive: bool,
) -> CTE:
    f = tables.facts.c
    filing = tables.filings.c
    annual = (
        research.observations(tables.filings, rights, as_of)
        .where(
            filing.form.in_(("annual", "annual-amended")),
            filing.issuer_id.in_(select(listings.c.issuer_id)),
        )
        .ext(distinct_on(filing.issuer_id))
        .order_by(
            filing.issuer_id,
            filing.period_end.desc(),
            filing.published_at.desc(),
            filing.revision.desc(),
            filing.id,
        )
        .cte()
    )
    currency, basis = (
        ("USD", "us_gaap") if research.market == "US" else ("INR", "ind_as")
    )
    concepts = (
        ("revenue", "operating_cash_flow", "net_income")
        if derive
        else ("revenue", "operating_cash_flow")
    )
    eligible = (
        research.observations(tables.facts, rights, as_of)
        .join(
            annual, and_(annual.c.id == f.filing_id, annual.c.issuer_id == f.issuer_id)
        )
        .where(
            f.period == "annual",
            f.currency == currency,
            f.basis == basis,
            f.unit == "currency",
            f.dimensions == {},
            f.period_end == annual.c.period_end,
            f.published_at == annual.c.published_at,
            (f.period_end - f.period_start).between(349, 384),
            f.concept.in_(concepts),
        )
        .ext(distinct_on(f.filing_id, f.fact_key))
        .order_by(f.filing_id, f.fact_key, f.revision.desc(), f.id)
        .cte()
    )
    e = eligible.c
    # An annual filing must have one coherent context for these financial inputs.
    values = (
        select(
            e.filing_id,
            func.max(e.value).filter(e.concept == "revenue").label("revenue"),
            func.max(e.value).filter(e.concept == "net_income").label("profit"),
            func.max(e.value)
            .filter(e.concept == "operating_cash_flow")
            .label("operating_cash_flow"),
            func.max(e.basis).label("basis"),
        )
        .group_by(e.filing_id)
        .having(
            func.count(func.distinct(e.period_start)) == 1,
            func.count(func.distinct(e.fiscal_year)) == 1,
            func.count() == func.count(func.distinct(e.concept)),
        )
        .cte()
    )
    v, a = values.c, annual.c
    return (
        select(
            listings,
            v.revenue,
            v.profit,
            v.operating_cash_flow,
            v.basis,
            case((v.revenue > 0, cast(v.profit, Numeric(100, 60)) / v.revenue)).label(
                "net_margin"
            ),
            case((v.filing_id.is_not(None), a.period_end)).label("period_end"),
            a.id.label("filing_id"),
            a.accession,
            a.source_ref.label("filing_source"),
            a.published_at,
            a.retrieved_at,
            a.revalidated_at,
            a.revision.label("filing_revision"),
        )
        .outerjoin(annual, a.issuer_id == listings.c.issuer_id)
        .outerjoin(values, v.filing_id == a.id)
        .cte()
    )


async def run_screen(
    research: Research, query: ScreenRequest, as_of: datetime, cursor_key: bytes
) -> ScreenResults:
    result = ScreenResults(market=research.market, as_of=as_of)
    catalog = await research.rights_window(financial=False)
    finance = await research.rights_window(financial=True)
    if catalog is None or finance is None:
        result.reason = "rights_unavailable"
        return result
    derive = await research.rights_window(financial=True, derive=True)
    result.margin_available = derive is not None
    if derive is None and (
        query.sort.field == "net_margin"
        or any(p.field == "net_margin" for p in query.filters)
    ):
        result.reason = "metric_unavailable"
        return result

    listings = research.listing_query(catalog, await research.trading_day(as_of)).cte()
    universe = annual_snapshot(research, finance, listings, as_of, derive is not None)
    u = universe.c
    scoped = select(universe)
    if query.exchange:
        scoped = scoped.where(u.exchange_mic == query.exchange)
    scoped_rows = scoped.cte()
    c = scoped_rows.c
    missing, predicates = [], []
    for predicate in query.filters:
        value = Decimal(predicate.value)
        field = c[predicate.field]
        missing.append(field.is_(None))
        if predicate.field == "net_margin":
            left, right = c.profit, c.revenue * value
        else:
            left, right = field, literal(value)
        comparison = left >= right if predicate.op == "gte" else left <= right
        predicates.append(and_(field.is_not(None), comparison))

    counts = (
        await research.db.execute(
            select(
                func.count().label("total"),
                func.count().filter(c.period_end.is_not(None)).label("covered"),
                func.count().filter(or_(literal(False), *missing)).label("missing"),
                func.md5(
                    func.string_agg(
                        func.concat_ws(
                            "|",
                            c.instrument_id,
                            c.symbol,
                            c.exchange_mic,
                            c.issuer_name,
                            c.filing_id,
                            c.period_end,
                            c.revenue,
                            c.profit,
                            c.operating_cash_flow,
                        ),
                        aggregate_order_by(literal(";"), c.instrument_id),
                    )
                ).label("stamp"),
            )
        )
    ).one()
    if counts.covered == 0 and not query.exchange:
        result.reason = "data_unavailable"
        return result
    result.universe_size = counts.total
    result.excluded_missing = counts.missing

    sort = (
        func.lower(c.issuer_name)
        if query.sort.field == "company"
        else c[query.sort.field]
    )
    ordered = sort.asc() if query.sort.direction == "asc" else sort.desc()
    rank = func.row_number().over(order_by=(ordered.nulls_last(), c.instrument_id))
    ranked = (
        select(
            scoped_rows, rank.label("position"), func.count().over().label("matches")
        )
        .where(*predicates)
        .cte()
    )
    signature = sha256(
        query.model_dump_json(exclude={"cursor", "limit", "as_of"}).encode()
    ).hexdigest()
    cursor_scope = f"{signature}:{as_of.isoformat()}:{counts.stamp}:{catalog.version}:{finance.version}:{derive is not None}"

    def cursor_for(instrument: UUID) -> str:
        value = digest(
            cursor_key, f"{cursor_scope}:{instrument.hex}".encode(), "sha256"
        ).hex()
        return f"{instrument.hex}.{value}"

    page = select(ranked).order_by(ranked.c.position).limit(query.limit + 1)
    if query.cursor:
        anchor = UUID(hex=query.cursor.split(".", 1)[0])
        if not compare_digest(query.cursor, cursor_for(anchor)):
            raise InvalidScreenCursor
        position = await research.db.scalar(
            select(ranked.c.position).where(ranked.c.instrument_id == anchor)
        )
        if position is None:
            raise InvalidScreenCursor
        page = page.where(ranked.c.position > position)

    rows = (await research.db.execute(page)).mappings().all()
    result.matched_count = rows[0]["matches"] if rows else 0
    for row in rows[: query.limit]:
        raw: dict[str, Any] = dict(row)
        source = (
            ObservationSource(
                id=raw["filing_id"],
                dataset_id=finance.dataset_id,
                rights_version=finance.version,
                source_ref=raw["filing_source"],
                revision=raw["filing_revision"],
                published_at=raw["published_at"],
                retrieved_at=raw["retrieved_at"],
                revalidated_at=raw["revalidated_at"],
            )
            if raw["period_end"]
            else None
        )
        result.items.append(
            ScreenRow(
                listing=InstrumentView.model_validate(raw),
                revenue=raw["revenue"],
                net_margin=net_margin(raw["profit"], raw["revenue"]).value,
                operating_cash_flow=raw["operating_cash_flow"],
                period_end=raw["period_end"],
                basis=raw["basis"],
                accession=raw["accession"] if source else None,
                source=source,
            )
        )
    if len(rows) > query.limit:
        result.next_cursor = cursor_for(result.items[-1].listing.instrument_id)
    return result
