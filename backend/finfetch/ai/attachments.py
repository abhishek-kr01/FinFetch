"""Owned local attachment fixtures, bounded processing, and transactional cleanup."""

import asyncio
import base64
import json
import os
import sys
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlsplit
from uuid import UUID

from google.genai import types
from openpyxl.utils.cell import range_boundaries  # type: ignore[import-untyped]
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from finfetch.ai.attachment_contracts import (
    ACCOUNT_BYTES,
    GLOBAL_BYTES,
    MAX_FILE,
    MAX_FILES,
    MAX_PAGES,
    Details,
    FileView,
    Format,
    Selection,
)
from finfetch.ai.models import ACTIVE_STATES, Attachment, Conversation, Message, Run
from finfetch.ai.presentation import Citation, Figure, Presentation
from finfetch.identity.models import Account
from finfetch.identity.service import IdentityError
from finfetch.settings import Settings

FORMATS = {"pdf", "csv", "xlsx", "png", "jpg", "txt", "docx"}
PARSER = Path(__file__).with_name("attachment_parser.py")
PARSER_TIMEOUT = 7
upload_slots = asyncio.Semaphore(2)


def enabled(settings: Settings) -> bool:
    return (
        settings.attachment_fixtures
        and settings.ai_fixtures
        and settings.auth_fixtures
        and settings.app_env in ("local", "test")
        and urlsplit(settings.app_origin).hostname in ("localhost", "127.0.0.1", "::1")
        and settings.database.host in ("localhost", "127.0.0.1", "::1")
        and not settings.database.query
    )


def unavailable() -> IdentityError:
    return IdentityError(
        422,
        "attachment_unavailable",
        "The file or selected scope is unavailable. Re-attach or change the selection.",
    )


def require_enabled(settings: Settings) -> None:
    if not enabled(settings):
        raise IdentityError(
            503,
            "attachments_disabled",
            "Private file analysis is unavailable. Use the text composer.",
        )


def filename_and_format(name: str) -> tuple[str, Format]:
    if (
        not 1 <= len(name) <= 120
        or any(unicodedata.category(char).startswith("C") for char in name)
        or any(char in name for char in "\\/<>:")
        or "." not in name
    ):
        raise IdentityError(
            422, "invalid_filename", "Choose a supported file with a valid name."
        )
    extension = name.rsplit(".", 1)[1].lower()
    if extension == "jpeg":
        extension = "jpg"
    if extension not in FORMATS:
        raise IdentityError(
            422, "unsupported_file", "Choose PDF, CSV, XLSX, PNG, JPG, TXT or DOCX."
        )
    return name, cast(Format, extension)


async def parse(
    raw: bytes, kind: Format, scope: Selection | None = None
) -> dict[str, Any]:
    # Never inherit application secrets into the parser process.
    env = {
        key: os.environ[key]
        for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP")
        if key in os.environ
    }
    try:
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-I",
            "-B",
            str(PARSER),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=env,
        )
        try:
            request = json.dumps(
                {
                    "data": base64.b64encode(raw).decode(),
                    "kind": kind,
                    "selection": scope.model_dump(mode="json") if scope else None,
                }
            ).encode()
            async with asyncio.timeout(PARSER_TIMEOUT):
                stdout, _ = await process.communicate(request)
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
        if process.returncode != 0 or len(stdout) > 5 * 1024**2:
            raise ValueError
        result = json.loads(stdout)
        if not isinstance(result, dict):
            raise ValueError
    except (TimeoutError, ValueError, OSError):
        raise IdentityError(
            422, "invalid_file", "File could not be processed within the safety limits."
        ) from None
    if "error" in result:
        raise IdentityError(422, "invalid_file", str(result["error"])[:180])
    return result


def view(row: Attachment, selection: Selection | None = None) -> FileView:
    return FileView(
        id=row.id,
        filename=row.filename,
        format=cast(Format, row.format),
        size_bytes=row.size_bytes,
        details=Details.model_validate(row.details),
        expires_at=row.expires_at,
        state="ready",
        selection=selection,
    )


async def owned(db: AsyncSession, owner: UUID, file_id: UUID) -> Attachment | None:
    return await db.scalar(
        select(Attachment)
        .join(Conversation, Conversation.id == Attachment.conversation_id)
        .where(Attachment.id == file_id, Conversation.owner_id == owner)
    )


async def store(
    db: AsyncSession,
    owner: UUID,
    conversation: UUID,
    name: str,
    kind: Format,
    raw: bytes,
    details: Details,
    at: datetime,
) -> FileView:
    # Account lock is held by the caller. Serialize the global quota with a
    # transaction advisory lock. All file bytes are committed or rolled back
    # with metadata, so a process crash cannot leave an untracked object.
    await db.execute(text("SELECT pg_advisory_xact_lock(718613916)"))
    global_count, global_size = (
        await db.execute(
            select(
                func.count(Attachment.id),
                func.coalesce(func.sum(Attachment.size_bytes), 0),
            )
        )
    ).one()
    count, size = (
        await db.execute(
            select(
                func.count(Attachment.id),
                func.coalesce(func.sum(Attachment.size_bytes), 0),
            )
            .select_from(Attachment)
            .join(Conversation, Conversation.id == Attachment.conversation_id)
            .where(Conversation.owner_id == owner)
        )
    ).one()
    if (
        count >= 100
        or size + len(raw) > ACCOUNT_BYTES
        or global_count >= 1000
        or global_size + len(raw) > GLOBAL_BYTES
    ):
        raise IdentityError(
            409,
            "storage_limit",
            "Attachment storage is full. Remove files before uploading.",
        )
    row = Attachment(
        conversation_id=conversation,
        filename=name,
        format=kind,
        content=raw,
        size_bytes=len(raw),
        details=details.model_dump(mode="json"),
        expires_at=at + timedelta(hours=24),
    )
    db.add(row)
    await db.flush()
    return view(row)


def validate_scope(row: Attachment, item: Selection) -> int:
    kind = row.format
    details = Details.model_validate(row.details)
    if kind == "pdf":
        start, end = item.page_from, item.page_to
        if (
            start is None
            or end is None
            or details.pages is None
            or not 1 <= start <= end <= details.pages
        ):
            raise unavailable()
        return end - start + 1
    if kind in ("csv", "xlsx"):
        sheet = next(
            (sheet for sheet in details.sheets or [] if sheet.name == item.sheet), None
        )
        if sheet is None or not item.cell_range:
            raise unavailable()
        left, top, right, bottom = range_boundaries(item.cell_range)
        if not (
            1 <= left <= right <= sheet.columns
            and 1 <= top <= bottom <= sheet.rows
            and (right - left + 1) * (bottom - top + 1) <= 400
        ):
            raise unavailable()
    elif item.sheet is not None or item.page_from is not None:
        raise unavailable()
    if item.page_from is not None:
        raise unavailable()
    return 0


def selections(raw: list[dict[str, Any]] | None) -> list[Selection]:
    return [Selection.model_validate(item) for item in raw or []]


async def check(
    db: AsyncSession,
    settings: Settings,
    owner: UUID,
    conversation: UUID,
    items: list[Selection],
    at: datetime,
    *,
    touch: bool = False,
    with_content: bool = False,
) -> list[Attachment]:
    if not items:
        return []
    require_enabled(settings)
    if len(items) > MAX_FILES or len({item.file_id for item in items}) != len(items):
        raise unavailable()
    query = (
        select(Attachment)
        .join(Conversation, Conversation.id == Attachment.conversation_id)
        .where(
            Conversation.owner_id == owner,
            Attachment.conversation_id == conversation,
            Attachment.id.in_([item.file_id for item in items]),
            Attachment.expires_at > at,
        )
    )
    if with_content:
        query = query.options(undefer(Attachment.content))
    rows = {row.id: row for row in await db.scalars(query)}
    if len(rows) != len(items):
        raise unavailable()
    ordered = [rows[item.file_id] for item in items]
    if (
        sum(validate_scope(row, item) for row, item in zip(ordered, items, strict=True))
        > MAX_PAGES
        or sum(row.size_bytes for row in ordered) > MAX_FILES * MAX_FILE
    ):
        raise IdentityError(
            422, "attachment_limit", "Select at most 20 PDF pages across three files."
        )
    if touch:
        for row in ordered:
            row.expires_at = at + timedelta(days=7)
    return ordered


async def message_views(
    db: AsyncSession,
    settings: Settings,
    owner: UUID,
    conversation: UUID,
    raw: list[dict[str, Any]] | None,
    at: datetime,
) -> list[FileView]:
    result = []
    for item in selections(raw):
        try:
            (row,) = await check(db, settings, owner, conversation, [item], at)
            result.append(view(row, item))
        except IdentityError:
            result.append(FileView(id=item.file_id, state="unavailable"))
    return result


def native_part(result: dict[str, Any]) -> types.Part:
    """Build the pinned SDK's native data part. Local runs never send it."""
    if "media" in result:
        media = base64.b64decode(result["media"], validate=True)
        mime = result["mime"]
        if not 0 < len(media) <= MAX_FILE or mime not in (
            "application/pdf",
            "image/png",
            "image/jpeg",
        ):
            raise unavailable()
        return types.Part.from_bytes(data=media, mime_type=mime)
    source = str(result["text"])
    if len(source.encode("utf-8")) > 16_384:
        raise unavailable()
    return types.Part.from_text(text=source)


async def analyze(
    rows: list[Attachment],
    items: list[Selection],
    presentations: list[Presentation] | None = None,
) -> str:
    summaries = []
    total_payload = 0
    figures: list[Figure] = []
    citations: list[Citation] = []
    for row, item in zip(rows, items, strict=True):
        result = await parse(row.content, cast(Format, row.format), item)
        part = native_part(result)
        size = (
            len(part.inline_data.data or b"")
            if part.inline_data
            else len((part.text or "").encode())
        )
        total_payload += size
        if total_payload > MAX_FILES * MAX_FILE:
            raise unavailable()
        summaries.append(f"{row.filename}\n{result['summary']!s}")
        if presentations is not None:
            for index, value in enumerate(result.get("figures", [])):
                refs = f"{row.id}:{index}"
                cells = ", ".join(value["cells"])
                if len(cells) > 800:
                    raise IdentityError(
                        422,
                        "attachment_limit",
                        "Select a smaller range for source details.",
                    )
                citations.append(
                    Citation(
                        id=refs,
                        label=row.filename,
                        details=f"Sheet {item.sheet} · Selected {item.cell_range} · Numeric cells {cells}",
                    )
                )
                figures.append(
                    Figure(
                        label=value["label"],
                        value=value["value"],
                        unit="unverified",
                        scope=f"Sheet {item.sheet} · {item.cell_range}",
                        refs=[refs],
                    )
                )
            if result.get("extracted_pages"):
                citations.append(
                    Citation(
                        id=str(row.id),
                        label=row.filename,
                        details=f"Text excerpt from original PDF pages {', '.join(map(str, result['extracted_pages']))}; selected {item.page_from}-{item.page_to}.",
                    )
                )
            elif row.format in ("txt", "docx"):
                citations.append(
                    Citation(
                        id=str(row.id),
                        label=row.filename,
                        details=f"Bounded excerpt of extracted text, lines 1-{result['excerpt_lines']}.",
                    )
                )
    # Local analysis is deliberately deterministic. Never report visual facts
    # or pretend that a Gemini call took place.
    response = "Synthetic attachment preview · local processing\n\n" + "\n\n".join(
        summaries
    )
    if len(response.encode("utf-8")) > 4096:
        raise IdentityError(
            422, "attachment_limit", "Select a smaller range or fewer files."
        )
    if len(citations) > 60:
        raise IdentityError(
            422, "attachment_limit", "Select fewer cells for source details."
        )
    if presentations is not None and citations:
        presentations.append(
            Presentation(
                kind="table" if figures else "sources",
                title="Selected synthetic file evidence",
                rows=figures,
                citations=citations,
            )
        )
    return response


async def remove(db: AsyncSession, row: Attachment, at: datetime) -> None:
    # The immutable selection in the user message remains as an unavailable
    # reference. Erase derived text and cancel runs before removing bytes.
    prompts = select(Message.id).where(
        Message.conversation_id == row.conversation_id,
        Message.attachment_refs.contains([{"file_id": str(row.id)}]),
    )
    await db.execute(
        update(Run)
        .where(Run.prompt_id.in_(prompts), Run.state.in_(ACTIVE_STATES))
        .values(
            state="cancelled",
            finished_at=at,
            revision=Run.revision + 1,
            tool_result={"attachment": True},
        )
    )
    await db.execute(
        update(Run)
        .where(Run.prompt_id.in_(prompts))
        .values(tool_result={"attachment": True})
    )
    for prompt in await db.scalars(select(Message).where(Message.id.in_(prompts))):
        prompt.attachment_refs = [
            {"file_id": str(row.id)} if item["file_id"] == str(row.id) else item
            for item in prompt.attachment_refs or []
        ]
    await db.delete(row)


async def purge_expired(db: AsyncSession, owner: UUID, at: datetime) -> int:
    rows = list(
        await db.scalars(
            select(Attachment)
            .join(Conversation, Conversation.id == Attachment.conversation_id)
            .where(Conversation.owner_id == owner, Attachment.expires_at <= at)
            .limit(100)
        )
    )
    for row in rows:
        await remove(db, row, at)
    return len(rows)


async def cleanup(settings: Settings, at: datetime) -> int:
    from finfetch.db import Database

    dbs = Database(settings.database)
    try:
        async with dbs.sessions.begin() as db:
            owners = list(
                await db.scalars(
                    select(Conversation.owner_id)
                    .join(Attachment, Attachment.conversation_id == Conversation.id)
                    .where(Attachment.expires_at <= at)
                    .distinct()
                    .limit(25)
                )
            )
        count = 0
        for owner in owners:
            async with dbs.sessions.begin() as db:
                await db.scalar(
                    select(Account.id).where(Account.id == owner).with_for_update()
                )
                count += await purge_expired(db, owner, at)
        return count
    finally:
        await dbs.close()


if __name__ == "__main__":
    from finfetch.identity.security import now

    settings = Settings.load()
    if settings.app_env not in ("local", "test") or settings.database.host not in (
        "localhost",
        "127.0.0.1",
        "::1",
    ):
        raise SystemExit("Attachment cleanup is limited to isolated local databases.")
    print("Expired attachments removed:", asyncio.run(cleanup(settings, now())))
