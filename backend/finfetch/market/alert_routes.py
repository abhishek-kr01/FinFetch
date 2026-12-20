from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response

from finfetch.identity.service import config
from finfetch.market import alerts
from finfetch.market.alert_contracts import (
    AlertList,
    AlertView,
    CreateAlert,
    Inbox,
    ReadState,
    UpdateAlert,
)
from finfetch.market.ingestion import database_time
from finfetch.market.watchlist_routes import Owner

router = APIRouter(tags=["alerts and notifications"])


@router.get("/alerts")
async def get_alerts(request: Request, owner: Owner) -> AlertList:
    db, account = owner
    return await alerts.list_alerts(
        db, config(request), account, await database_time(db)
    )


@router.post("/alerts", status_code=201)
async def create_alert(request: Request, owner: Owner, body: CreateAlert) -> AlertView:
    db, account = owner
    return await alerts.create(
        db, config(request), account, body, await database_time(db)
    )


@router.patch("/alerts/{alert_id}")
async def change_alert(
    request: Request, owner: Owner, alert_id: UUID, body: UpdateAlert
) -> AlertView:
    db, account = owner
    row = await alerts.owned(db, account, alert_id)
    return await alerts.update(db, config(request), row, body, await database_time(db))


@router.delete("/alerts/{alert_id}", status_code=204)
async def delete_alert(owner: Owner, alert_id: UUID) -> Response:
    db, account = owner
    await db.delete(await alerts.owned(db, account, alert_id))
    return Response(status_code=204)


@router.get("/notifications")
async def get_notifications(
    request: Request,
    owner: Owner,
    unread: bool = False,
    cursor: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=25)] = 20,
) -> Inbox:
    db, account = owner
    return await alerts.inbox(
        db, config(request), account, await database_time(db), unread, cursor, limit
    )


@router.patch("/notifications/{notification_id}", status_code=204)
async def change_read_state(
    owner: Owner, notification_id: UUID, body: ReadState
) -> Response:
    db, account = owner
    await alerts.mark_read(
        db, account, notification_id, body.read, await database_time(db)
    )
    return Response(status_code=204)
