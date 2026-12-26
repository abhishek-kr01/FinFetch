from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from sqlalchemy import select

from finfetch.identity.service import config
from finfetch.library import service
from finfetch.library.contracts import (
    Category,
    FileFilter,
    Item,
    Kind,
    NoteInput,
    Page,
    RenameInput,
    Sort,
)
from finfetch.library.models import ReportBookmark, ResearchNote
from finfetch.market.ingestion import database_time
from finfetch.market.watchlist_routes import Owner

router = APIRouter(tags=["research library"])


@router.get("/library")
async def collection(
    request: Request,
    owner: Owner,
    category: Category = "all",
    q: Annotated[str, Query(max_length=100)] = "",
    sort: Sort = "updated",
    file_scope: FileFilter = "all",
    cursor: Annotated[str | None, Query(max_length=60)] = None,
    limit: Annotated[int, Query(ge=1, le=25)] = 15,
) -> Page:
    db, account = owner
    return await service.collection(
        db,
        config(request),
        account,
        await database_time(db),
        category,
        q,
        sort,
        cursor,
        limit,
        file_scope,
    )


@router.get("/library/report-bookmarks")
async def report_bookmarks(owner: Owner) -> list[UUID]:
    db, account = owner
    return list(
        await db.scalars(
            select(ReportBookmark.report_id).where(ReportBookmark.owner_id == account)
        )
    )


@router.put("/library/report-bookmarks/{report_id}", status_code=204)
async def save_report(request: Request, owner: Owner, report_id: UUID) -> Response:
    db, account = owner
    await service.save_report(
        db, config(request), account, report_id, await database_time(db)
    )
    return Response(status_code=204)


@router.delete("/library/report-bookmarks/{report_id}", status_code=204)
async def remove_report(owner: Owner, report_id: UUID) -> Response:
    db, account = owner
    row = await db.get(ReportBookmark, (account, report_id))
    if row is not None:
        await db.delete(row)
    return Response(status_code=204)


@router.post("/library/notes", status_code=201)
async def create_note(owner: Owner, body: NoteInput) -> Item:
    db, account = owner
    return await service.create_note(db, account, body)


@router.put("/library/notes/{note_id}")
async def edit_note(owner: Owner, note_id: UUID, body: NoteInput) -> Item:
    db, account = owner
    row = await service.owned_record(db, account, "note", note_id)
    assert isinstance(row, ResearchNote)
    row.title, row.content, row.updated_at = (
        body.title,
        body.content,
        await database_time(db),
    )
    return service.note_view(row)


@router.get("/library/{kind}/{item_id}")
async def read_item(request: Request, owner: Owner, kind: Kind, item_id: UUID) -> Item:
    db, account = owner
    return await service.read(
        db, config(request), account, kind, item_id, await database_time(db)
    )


@router.patch("/library/{kind}/{item_id}", status_code=204)
async def rename_item(
    owner: Owner, kind: Kind, item_id: UUID, body: RenameInput
) -> Response:
    db, account = owner
    await service.rename(
        db, account, kind, item_id, body.title, await database_time(db)
    )
    return Response(status_code=204)


@router.delete("/library/{kind}/{item_id}", status_code=204)
async def remove_item(owner: Owner, kind: Kind, item_id: UUID) -> Response:
    db, account = owner
    await service.remove(db, account, kind, item_id)
    return Response(status_code=204)
