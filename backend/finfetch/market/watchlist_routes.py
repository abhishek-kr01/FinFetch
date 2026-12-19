from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.api.contracts import Problem
from finfetch.identity.service import (
    config,
    database,
    fixtures,
    protect,
    require_session,
)
from finfetch.market import watchlists
from finfetch.market.ingestion import database_time
from finfetch.market.watchlist_contracts import (
    AddMember,
    MemberReference,
    MemberResearch,
    MemberUpdate,
    WatchlistName,
    WatchlistSummary,
    WatchlistView,
)

router = APIRouter(
    tags=["watchlists"],
    responses={code: {"model": Problem} for code in (401, 403, 404, 409, 422, 503)},
)


async def connection(request: Request) -> AsyncIterator[tuple[AsyncSession, UUID]]:
    fixtures(request)
    writing = request.method != "GET"
    if writing:
        protect(request)
    async with database(request).sessions.begin() as db:
        account, _ = await require_session(request, db, lock=True)
        yield db, account.id


Owner = Annotated[tuple[AsyncSession, UUID], Depends(connection)]


@router.get("/watchlists")
async def list_watchlists(owner: Owner) -> list[WatchlistSummary]:
    db, account_id = owner
    return await watchlists.summaries(db, account_id)


@router.post("/watchlists", status_code=201)
async def create_watchlist(owner: Owner, body: WatchlistName) -> WatchlistSummary:
    db, account_id = owner
    return await watchlists.save_name(db, account_id, body.name)


@router.get("/watchlists/{list_id}")
async def read_watchlist(
    request: Request, owner: Owner, list_id: UUID
) -> WatchlistView:
    db, account_id = owner
    row = await watchlists.owned(db, account_id, list_id)
    return await watchlists.view(db, config(request), row, await database_time(db))


@router.patch("/watchlists/{list_id}")
async def rename_watchlist(
    owner: Owner, list_id: UUID, body: WatchlistName
) -> WatchlistSummary:
    db, account_id = owner
    row = await watchlists.owned(db, account_id, list_id)
    return await watchlists.save_name(db, account_id, body.name, row)


@router.delete("/watchlists/{list_id}", status_code=204)
async def delete_watchlist(owner: Owner, list_id: UUID) -> Response:
    db, account_id = owner
    row = await watchlists.owned(db, account_id, list_id)
    await db.delete(row)
    return Response(status_code=204)


@router.post("/watchlists/{list_id}/items")
async def add_watchlist_member(
    request: Request, owner: Owner, list_id: UUID, body: AddMember
) -> MemberReference:
    db, account_id = owner
    row = await watchlists.owned(db, account_id, list_id)
    return await watchlists.add_member(
        db, config(request), row, body, await database_time(db)
    )


@router.patch("/watchlists/{list_id}/items/{instrument_id}")
async def update_watchlist_member(
    owner: Owner, list_id: UUID, instrument_id: UUID, body: MemberUpdate
) -> MemberReference:
    db, account_id = owner
    row = await watchlists.owned(db, account_id, list_id)
    return await watchlists.update_member(db, row, instrument_id, body)


@router.delete("/watchlists/{list_id}/items/{instrument_id}", status_code=204)
async def delete_watchlist_member(
    owner: Owner, list_id: UUID, instrument_id: UUID
) -> Response:
    db, account_id = owner
    row = await watchlists.owned(db, account_id, list_id)
    await watchlists.remove_member(db, row, instrument_id)
    return Response(status_code=204)


@router.get("/watchlists/{list_id}/items/{instrument_id}/research")
async def read_watchlist_member_research(
    request: Request, owner: Owner, list_id: UUID, instrument_id: UUID
) -> MemberResearch:
    db, account_id = owner
    row = await watchlists.owned(db, account_id, list_id)
    return await watchlists.details(
        db, config(request), row, instrument_id, await database_time(db)
    )
