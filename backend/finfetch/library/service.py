"""Owned research references projected through current domain permissions."""

from datetime import UTC, datetime
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.ai import attachments
from finfetch.ai import service as ai
from finfetch.ai.attachment_contracts import FileView
from finfetch.ai.models import Attachment, Conversation, Run
from finfetch.identity.security import now
from finfetch.identity.service import IdentityError
from finfetch.library.contracts import (
    Category,
    FileFilter,
    Item,
    Kind,
    NoteInput,
    Page,
    Sort,
)
from finfetch.library.models import ReportBookmark, ResearchNote
from finfetch.market import disclosures, news
from finfetch.market.comparison_contracts import ComparisonSpec
from finfetch.market.contracts import MarketCode
from finfetch.market.financial_fixtures import LAST_CLOSE
from finfetch.market.models import (
    NewsBookmark,
    SavedComparisonRecord,
    SavedScreenRecord,
)
from finfetch.market.research import Research
from finfetch.market.screen_contracts import ScreenSpec
from finfetch.settings import Settings

MARKETS: tuple[MarketCode, ...] = ("US", "IN")
KINDS: tuple[Kind, ...] = (
    "screener",
    "comparison",
    "news",
    "report",
    "note",
    "response",
    "chat",
    "file",
)


def missing() -> IdentityError:
    return IdentityError(404, "not_found", "Saved item not found.")


def unavailable(item: Item) -> Item:
    # Keep the owned reference and timestamps for removal; withhold original content.
    return Item(
        kind=item.kind,
        id=item.id,
        title="Unavailable saved item",
        saved_at=item.saved_at,
        updated_at=item.updated_at,
        available=False,
    )


def note_view(row: ResearchNote) -> Item:
    return Item(
        kind="note",
        id=row.id,
        title=row.title,
        saved_at=row.created_at,
        updated_at=row.updated_at,
        content=row.content,
    )


def file_item(file: FileView) -> Item:
    return Item(
        kind="file",
        id=file.id,
        title=file.label or file.filename or "Unavailable file",
        saved_at=file.saved_at or file.created_at,
        updated_at=file.updated_at or file.created_at,
        available=file.state == "ready",
        mode="synthetic",
        metadata=[file.filename or "", file.format or "", file.scope or ""],
        file=file,
    )


async def research_item(
    db: AsyncSession,
    settings: Settings,
    row: SavedScreenRecord | SavedComparisonRecord,
    at: datetime,
) -> Item:
    kind: Kind = "screener" if isinstance(row, SavedScreenRecord) else "comparison"
    item = Item(
        kind=kind,
        id=row.id,
        title=row.title,
        saved_at=row.created_at,
        updated_at=row.updated_at,
    )
    if not settings.research_fixtures or row.version != 1:
        return unavailable(item)
    try:
        if isinstance(row, SavedScreenRecord):
            spec = ScreenSpec.model_validate(row.spec)
            research = Research(db, settings, spec.market, at)
            if await research.rights_window(financial=False) is None:
                return unavailable(item)
            return item.model_copy(
                update={"screen": spec, "markets": [spec.market], "mode": "synthetic"}
            )
        comparison = ComparisonSpec.model_validate(row.spec)
        for selected in comparison.listings:
            research = Research(db, settings, selected.market, at)
            if (
                await research.listing(
                    selected.instrument_id,
                    await research.trading_day(LAST_CLOSE[selected.market]),
                )
                is None
            ):
                return unavailable(item)
        return item.model_copy(
            update={
                "comparison": comparison,
                "markets": sorted(
                    {selected.market for selected in comparison.listings}
                ),
                "mode": "synthetic",
                "metadata": [f"{len(comparison.listings)} companies"],
            }
        )
    except ValidationError:
        return unavailable(item)


async def report_views(
    db: AsyncSession, settings: Settings, owner: UUID, ids: set[UUID], at: datetime
) -> dict[UUID, disclosures.ReportView]:
    if not ids:
        return {}
    result: dict[UUID, disclosures.ReportView] = {}
    for market in MARKETS:
        page = await disclosures.page(
            db,
            settings,
            market,
            "reports",
            at,
            owner,
            None,
            None,
            "",
            None,
            None,
            None,
            30,
            None,
            len(ids),
            report_ids=ids,
            private=True,
        )
        result.update(
            {
                item.id: item
                for item in page.items
                if isinstance(item, disclosures.ReportView)
            }
        )
    return result


async def source_items(
    db: AsyncSession, settings: Settings, owner: UUID, kind: Kind, at: datetime
) -> list[Item]:
    if kind == "report":
        reports = list(
            await db.scalars(
                select(ReportBookmark).where(ReportBookmark.owner_id == owner)
            )
        )
        visible = await report_views(
            db, settings, owner, {row.report_id for row in reports}, at
        )
        result = []
        for bookmark in reports:
            item = Item(
                kind="report",
                id=bookmark.report_id,
                title="Unavailable saved report",
                saved_at=bookmark.created_at,
                updated_at=bookmark.created_at,
                available=False,
            )
            report = visible.get(bookmark.report_id)
            if report is not None:
                metadata = [
                    report.publisher,
                    report.form,
                    f"Filed {report.filing_date.isoformat()}",
                    f"Source {report.source_status}",
                ]
                if report.period_end:
                    metadata.append(f"Period ended {report.period_end.isoformat()}")
                item = item.model_copy(
                    update={
                        "title": report.title,
                        "available": True,
                        "markets": [report.market],
                        "mode": report.mode,
                        "metadata": metadata,
                        "source_url": report.original_url,
                    }
                )
            result.append(item)
        return result
    bookmarks = list(
        await db.scalars(select(NewsBookmark).where(NewsBookmark.owner_id == owner))
    )
    headlines: dict[UUID, news.NewsView] = {}
    if bookmarks:
        for market in MARKETS:
            page = await news.page(
                db,
                settings,
                market,
                at,
                owner,
                "saved",
                None,
                None,
                "",
                None,
                None,
                None,
                len(bookmarks),
            )
            headlines.update({row.id: row for row in page.items})
    result = []
    for saved in bookmarks:
        item = Item(
            kind="news",
            id=saved.news_id,
            title="Unavailable saved news",
            saved_at=saved.created_at,
            updated_at=saved.created_at,
            available=False,
        )
        headline = headlines.get(saved.news_id)
        if headline is not None:
            item = item.model_copy(
                update={
                    "title": headline.headline,
                    "available": True,
                    "markets": [headline.market],
                    "mode": headline.mode,
                    "metadata": [
                        headline.publisher,
                        f"Published {headline.published_date.isoformat()}",
                        f"Source {headline.source_status}",
                    ],
                    "source_url": headline.original_url,
                }
            )
        result.append(item)
    return result


async def collect(
    db: AsyncSession,
    settings: Settings,
    owner: UUID,
    at: datetime,
    category: Category = "all",
) -> list[Item]:
    items: list[Item] = []
    if category in ("all", "screener"):
        rows = await db.scalars(
            select(SavedScreenRecord).where(SavedScreenRecord.owner_id == owner)
        )
        items.extend([await research_item(db, settings, row, at) for row in rows])
    if category in ("all", "comparison"):
        comparisons = await db.scalars(
            select(SavedComparisonRecord).where(SavedComparisonRecord.owner_id == owner)
        )
        items.extend(
            [await research_item(db, settings, row, at) for row in comparisons]
        )
    if category in ("all", "news"):
        items.extend(await source_items(db, settings, owner, "news", at))
    if category in ("all", "report"):
        items.extend(await source_items(db, settings, owner, "report", at))
    if category in ("all", "note"):
        notes = await db.scalars(
            select(ResearchNote).where(ResearchNote.owner_id == owner)
        )
        items.extend(note_view(row) for row in notes)
    if category in ("all", "chat"):
        conversations = await ai.list_conversations(db, owner)
        items.extend(
            Item(
                kind="chat",
                id=row.id,
                title=row.title,
                saved_at=row.created_at,
                updated_at=row.updated_at,
                conversation_id=row.id,
            )
            for row in conversations
        )
    if category in ("all", "response"):
        # Only owner-authored titles and timestamps are used for search/sort. Evidence
        # is revalidated for the returned page and on open, without loading every run.
        runs = await db.execute(
            select(
                Run.id,
                Run.saved_title,
                Run.saved_at,
                Run.saved_updated_at,
                Run.conversation_id,
                Run.response_id,
                Conversation.title,
            )
            .join(Conversation, Run.conversation_id == Conversation.id)
            .where(
                Run.owner_id == owner,
                Conversation.owner_id == owner,
                Run.saved_at.is_not(None),
            )
        )
        for (
            run_id,
            saved_title,
            saved_at,
            updated_at,
            conversation_id,
            response_id,
            title,
        ) in runs:
            if saved_at is not None:
                items.append(
                    Item(
                        kind="response",
                        id=run_id,
                        title=saved_title or f"AI response in {title}",
                        saved_at=saved_at,
                        updated_at=updated_at or saved_at,
                        metadata=["Local AI preview"],
                        conversation_id=conversation_id,
                        response_id=response_id,
                    )
                )
    return items


async def recheck_response(
    db: AsyncSession, settings: Settings, owner: UUID, item: Item, at: datetime
) -> Item:
    if item.kind != "response":
        return item
    run, response = await ai.get_run(db, owner, item.id)
    if (
        run.saved_at is None
        or not (await ai.run_view(db, settings, run, response, at)).can_save
    ):
        return unavailable(item)
    return item


async def collection(
    db: AsyncSession,
    settings: Settings,
    owner: UUID,
    at: datetime,
    category: Category,
    q: str,
    sort: Sort,
    cursor: str | None,
    limit: int,
    file_scope: FileFilter = "all",
) -> Page:
    items = await collect(db, settings, owner, at)
    files = await attachments.collection(db, settings, owner, at)
    items.extend(file_item(file) for file in files.items)
    query = q.strip().casefold()
    if query:
        items = [
            item
            for item in items
            if query
            in " ".join(
                [item.title, item.content or "", *item.metadata, *item.markets]
            ).casefold()
        ]
    counts = {kind: sum(item.kind == kind for item in items) for kind in KINDS}
    file_counts: dict[FileFilter, int] = {
        "library": sum(
            item.file is not None and item.file.scope == "library" for item in items
        ),
        "chat": sum(
            item.file is not None and item.file.scope == "chat" for item in items
        ),
        "all": counts["file"],
    }
    all_count = len(items) - file_counts["chat"]
    selected = [item for item in items if category == "all" or item.kind == category]
    if category == "all":
        selected = [
            item
            for item in selected
            if item.file is None or item.file.scope == "library"
        ]
    elif category == "file" and file_scope != "all":
        selected = [
            item for item in selected if item.file and item.file.scope == file_scope
        ]
    total = len(selected)
    selected.sort(key=lambda item: (item.kind, item.id))
    if sort == "title":
        selected.sort(key=lambda item: item.title.casefold())
    elif sort == "size":
        selected.sort(
            key=lambda item: item.file.size_bytes or 0 if item.file else 0, reverse=True
        )
    else:
        selected.sort(
            key=lambda item: (
                (item.updated_at if sort == "updated" else item.saved_at)
                or datetime.min.replace(tzinfo=UTC)
            ),
            reverse=True,
        )
    if cursor:
        index = next(
            (
                i
                for i, item in enumerate(selected)
                if f"{item.kind}:{item.id}" == cursor
            ),
            None,
        )
        if index is None:
            raise IdentityError(
                422, "invalid_library_cursor", "Refresh the Library to continue."
            )
        selected = selected[index + 1 :]
    rows = [
        await recheck_response(db, settings, owner, item, at)
        for item in selected[:limit]
    ]
    next_cursor = f"{rows[-1].kind}:{rows[-1].id}" if len(selected) > limit else None
    return Page(
        items=rows,
        counts=counts,
        total=total,
        all_count=all_count,
        file_counts=file_counts,
        storage=files.usage,
        files_enabled=files.enabled,
        next_cursor=next_cursor,
    )


async def read(
    db: AsyncSession,
    settings: Settings,
    owner: UUID,
    kind: Kind,
    id_: UUID,
    at: datetime,
) -> Item:
    if kind == "file":
        row = await attachments.owned(db, owner, id_)
        if row is None:
            raise missing()
        return file_item(
            attachments.view(
                row,
                available=attachments.enabled(settings)
                and attachments.current(row, at),
            )
        )
    item = next(
        (
            item
            for item in await collect(db, settings, owner, at, kind)
            if item.id == id_
        ),
        None,
    )
    if item is None:
        raise missing()
    return await recheck_response(db, settings, owner, item, at)


async def owned_record(
    db: AsyncSession, owner: UUID, kind: Kind, id_: UUID
) -> (
    SavedScreenRecord
    | SavedComparisonRecord
    | ResearchNote
    | Conversation
    | Run
    | NewsBookmark
    | ReportBookmark
    | Attachment
):
    row: (
        SavedScreenRecord
        | SavedComparisonRecord
        | ResearchNote
        | Conversation
        | Run
        | NewsBookmark
        | ReportBookmark
        | Attachment
        | None
    )
    if kind == "screener":
        row = await db.get(SavedScreenRecord, id_)
    elif kind == "comparison":
        row = await db.get(SavedComparisonRecord, id_)
    elif kind == "note":
        row = await db.get(ResearchNote, id_)
    elif kind == "chat":
        row = await ai.owned(db, owner, id_)
    elif kind == "response":
        row = await db.get(Run, id_)
        if row is not None and row.saved_at is None:
            row = None
    elif kind == "news":
        row = await db.get(NewsBookmark, (owner, id_))
    elif kind == "file":
        row = await attachments.owned(db, owner, id_)
    else:
        row = await db.get(ReportBookmark, (owner, id_))
    if row is None or row.owner_id != owner:
        raise missing()
    return row


async def create_note(db: AsyncSession, owner: UUID, body: NoteInput) -> Item:
    count = await db.scalar(
        select(func.count())
        .select_from(ResearchNote)
        .where(ResearchNote.owner_id == owner)
    )
    if count is not None and count >= 100:
        raise IdentityError(409, "note_limit", "Remove a note before creating another.")
    row = ResearchNote(owner_id=owner, title=body.title, content=body.content)
    db.add(row)
    await db.flush()
    return note_view(row)


async def rename(
    db: AsyncSession, owner: UUID, kind: Kind, id_: UUID, title: str, at: datetime
) -> None:
    row = await owned_record(db, owner, kind, id_)
    if isinstance(row, (SavedScreenRecord, SavedComparisonRecord)):
        if len(title) > 80:
            raise IdentityError(422, "invalid_title", "Use up to 80 characters.")
        model = type(row)
        if (
            await db.scalar(
                select(model.id).where(
                    model.owner_id == owner, model.title == title, model.id != id_
                )
            )
            is not None
        ):
            raise IdentityError(
                409, "duplicate_title", "A saved item with this name already exists."
            )
        row.title, row.updated_at = title, at
    elif isinstance(row, (ResearchNote, Conversation)):
        if isinstance(row, Conversation) and len(title) > 100:
            raise IdentityError(422, "invalid_title", "Use up to 100 characters.")
        row.title, row.updated_at = title, at
    elif isinstance(row, Run):
        row.saved_title, row.saved_updated_at = title, at
    elif isinstance(row, Attachment):
        row.label, row.updated_at = title, at
    else:
        raise IdentityError(
            422, "rename_unavailable", "Publisher titles cannot be renamed."
        )


async def remove(db: AsyncSession, owner: UUID, kind: Kind, id_: UUID) -> None:
    row = await owned_record(db, owner, kind, id_)
    if isinstance(row, Run):
        row.saved_at = row.saved_title = row.saved_updated_at = None
    elif isinstance(row, Attachment):
        await attachments.remove(db, row, now())
    else:
        await db.delete(row)


async def save_report(
    db: AsyncSession, settings: Settings, owner: UUID, report_id: UUID, at: datetime
) -> None:
    if report_id not in await report_views(db, settings, owner, {report_id}, at):
        raise IdentityError(404, "report_unavailable", "This report is unavailable.")
    if await db.get(ReportBookmark, (owner, report_id)) is not None:
        return
    count = await db.scalar(
        select(func.count())
        .select_from(ReportBookmark)
        .where(ReportBookmark.owner_id == owner)
    )
    if count is not None and count >= 500:
        raise IdentityError(
            409, "bookmark_limit", "Remove a report before saving another."
        )
    db.add(ReportBookmark(owner_id=owner, report_id=report_id))
