from datetime import date

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.market.contracts import CatalogScope, CatalogSnapshot, Right
from finfetch.market.models import Instrument, InstrumentSymbol, Issuer
from finfetch.market.service import CatalogUnavailable


async def store_catalog(
    db: AsyncSession,
    scope: CatalogScope,
    snapshot: CatalogSnapshot,
    grant: Right,
    start: date,
    through: date,
) -> None:
    # An incremental snapshot can close a previously stored ticker when a new one takes effect.
    earlier = await db.execute(
        select(InstrumentSymbol.instrument_id, InstrumentSymbol.valid_from).where(
            InstrumentSymbol.dataset_id == scope.dataset_id,
            InstrumentSymbol.valid_from < start,
            or_(InstrumentSymbol.valid_to.is_(None), InstrumentSymbol.valid_to > start),
        )
    )
    overlapping = {(instrument, valid_from) for instrument, valid_from in earlier}
    rows = sorted(
        (
            row
            for row in snapshot.listings
            if row.valid_from <= through
            and (
                row.valid_to is None
                or row.valid_to > start
                or (row.instrument_id, row.valid_from) in overlapping
            )
        ),
        key=lambda row: (row.valid_from, row.exchange_mic, row.instrument_id),
    )
    seen = {(row.instrument_id, row.valid_from) for row in rows}
    if len(seen) != len(rows):
        raise CatalogUnavailable

    for row in rows:
        issuer = insert(Issuer).values(
            id=row.issuer_id,
            mode="synthetic",
            name=row.issuer_name,
            domicile=row.issuer_domicile,
        )
        saved_issuer = await db.scalar(
            issuer.on_conflict_do_update(
                index_elements=[Issuer.id],
                set_={"name": issuer.excluded.name},
                where=(Issuer.mode == "synthetic")
                & (Issuer.domicile == row.issuer_domicile),
            ).returning(Issuer.id)
        )
        instrument = insert(Instrument).values(
            id=row.instrument_id,
            issuer_id=row.issuer_id,
            exchange_mic=row.exchange_mic,
            mode="synthetic",
            currency=row.currency,
            kind="equity",
        )
        saved_instrument = await db.scalar(
            instrument.on_conflict_do_update(
                index_elements=[Instrument.id],
                set_={"kind": instrument.excluded.kind},
                where=(Instrument.mode == "synthetic")
                & (Instrument.issuer_id == row.issuer_id)
                & (Instrument.exchange_mic == row.exchange_mic)
                & (Instrument.currency == row.currency),
            ).returning(Instrument.id)
        )
        if saved_issuer is None or saved_instrument is None:
            raise CatalogUnavailable

        alias = insert(InstrumentSymbol).values(
            instrument_id=row.instrument_id,
            exchange_mic=row.exchange_mic,
            mode="synthetic",
            symbol=row.symbol,
            valid_from=row.valid_from,
            valid_to=row.valid_to,
            dataset_id=scope.dataset_id,
            rights_version=grant.version,
            source_ref=snapshot.source_ref,
        )
        saved_alias = await db.scalar(
            alias.on_conflict_do_update(
                index_elements=[
                    InstrumentSymbol.instrument_id,
                    InstrumentSymbol.valid_from,
                ],
                set_={
                    "valid_to": alias.excluded.valid_to,
                    "rights_version": grant.version,
                    "source_ref": snapshot.source_ref,
                    "recorded_at": func.clock_timestamp(),
                },
                where=(InstrumentSymbol.dataset_id == scope.dataset_id)
                & (InstrumentSymbol.symbol == row.symbol),
            ).returning(InstrumentSymbol.instrument_id)
        )
        if saved_alias is None:
            raise CatalogUnavailable
