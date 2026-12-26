import asyncio
import json
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Annotated, cast
from urllib.parse import quote, unquote
from uuid import UUID

from anyio import CancelScope
from fastapi import APIRouter, Header, Query, Request, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError

from finfetch.ai import attachments, intents, research_tools, service, tool_loop
from finfetch.ai.attachment_contracts import (
    MAX_FILE,
    Details,
    FileCollection,
    FileImpact,
    FileLabel,
    FilePreview,
    FileView,
    Selection,
)
from finfetch.ai.contracts import (
    Ask,
    ConversationView,
    History,
    Rename,
    RunState,
    RunView,
    Status,
    fixture_context,
)
from finfetch.ai.models import ACTIVE_STATES, Message, Run
from finfetch.ai.presentation import Presentation
from finfetch.ai.provider import FixtureProvider
from finfetch.ai.research_context import ContextLabel, ResearchContext
from finfetch.identity.models import Account
from finfetch.identity.security import now
from finfetch.identity.service import (
    IdentityError,
    config,
    database,
    fixtures,
    protect,
    require_session,
    throttle,
)
from finfetch.market.contracts import MarketCode
from finfetch.market.watchlist_routes import Owner

router = APIRouter(tags=["AI conversations"])
RequestKey = Annotated[UUID, Header(alias="Idempotency-Key")]


def require_fixture(request: Request) -> None:
    if not config(request).ai_fixtures:
        raise service.unavailable()


@router.get("/ai/status")
async def status(request: Request, owner: Owner) -> Status:
    db, account = owner
    await service.expire(db, account, now())
    await attachments.purge_expired(db, account, now())
    enabled = config(request).ai_fixtures
    return Status(
        mode="fixture" if enabled else "off",
        contexts=[fixture_context("US"), fixture_context("IN")] if enabled else [],
        active_run=await service.active(db, config(request), account, now()),
        research_tools=enabled and config(request).research_fixtures,
        attachments=attachments.enabled(config(request)),
    )


@router.post("/ai/runs/{run_id}/export")
async def export_response(
    request: Request, owner: Owner, run_id: UUID
) -> dict[str, str]:
    db, account = owner
    run, response = await service.get_run(db, account, run_id)
    view = await service.run_view(db, config(request), run, response, now())
    if not view.can_export:
        raise IdentityError(
            403,
            "export_unavailable",
            "Current source permissions restrict copying and export.",
        )
    output = [view.content]
    if view.presentation is None:
        return {"text": view.content}
    output.append(view.presentation.title)
    output.extend(
        f"{row.label}: {row.value} {row.unit} · {row.scope} [{', '.join(row.refs)}]"
        for row in view.presentation.rows
    )
    output.extend(
        f"[{source.id}] {source.label} · {source.details}"
        for source in view.presentation.citations
    )
    return {"text": "\n".join(output)}


@router.post("/ai/runs/{run_id}/save")
async def save_response(request: Request, owner: Owner, run_id: UUID) -> RunView:
    db, account = owner
    run, response = await service.get_run(db, account, run_id)
    view = await service.run_view(db, config(request), run, response, now())
    if not view.can_save:
        raise IdentityError(
            403, "save_unavailable", "Current evidence is unavailable for saving."
        )
    if run.saved_at is None:
        run.saved_at = now()
    return view.model_copy(update={"saved": True})


@router.delete("/ai/runs/{run_id}/save")
async def unsave_response(owner: Owner, run_id: UUID) -> Response:
    db, account = owner
    run, _ = await service.get_run(db, account, run_id)
    run.saved_at = None
    run.saved_title = None
    run.saved_updated_at = None
    return Response(status_code=204)


@router.post("/files", status_code=201)
async def upload_file(request: Request) -> FileView:
    fixtures(request)
    protect(request)
    attachments.require_enabled(config(request))
    if (
        request.headers.get("x-finfetch-synthetic") != "true"
        or request.headers.get("content-type") != "application/octet-stream"
    ):
        raise IdentityError(
            422, "synthetic_required", "Choose a non-sensitive synthetic fixture file."
        )
    scope = request.headers.get("x-finfetch-scope", "chat")
    conversation: UUID | None = None
    if scope == "chat":
        try:
            conversation = UUID(request.headers.get("x-finfetch-conversation", ""))
        except ValueError:
            raise service.missing() from None
    elif scope != "library" or request.headers.get("x-finfetch-conversation"):
        raise IdentityError(
            422, "invalid_file_scope", "Choose a chat or explicitly save to Library."
        )
    name, kind = attachments.filename_and_format(
        unquote(request.headers.get("x-finfetch-filename", ""))
    )
    async with database(request).sessions.begin() as db:
        account, _ = await require_session(request, db)
        owner = account.id
        if conversation is not None:
            await service.owned(db, owner, conversation)
    await throttle(request, "attachment_upload", str(owner), maximum=12)
    if attachments.upload_slots.locked():
        raise IdentityError(
            429, "attachment_busy", "File checking is busy. Try again shortly.", 5
        )
    async with attachments.upload_slots:
        data = bytearray()
        try:
            async with asyncio.timeout(5):
                async for chunk in request.stream():
                    if len(data) + len(chunk) > MAX_FILE:
                        raise IdentityError(
                            413, "file_limit", "Choose a file up to 3 MiB."
                        )
                    data.extend(chunk)
        except TimeoutError:
            raise IdentityError(
                408, "upload_timeout", "Upload timed out. Try a smaller file."
            ) from None
        raw = bytes(data)
        parsed = await attachments.parse(raw, kind)
        details = Details.model_validate(parsed["details"])
        if kind in ("csv", "xlsx") and not details.sheets:
            raise IdentityError(
                422, "invalid_file", "Spreadsheet has no selectable cells."
            )
        async with database(request).sessions.begin() as db:
            account, _ = await require_session(request, db, lock=True)
            if account.id != owner:
                raise service.missing()
            if conversation is not None:
                await service.owned(db, owner, conversation)
            await attachments.purge_expired(db, owner, now())
            return await attachments.store(
                db, owner, conversation, name, kind, raw, details, now()
            )


@router.get("/files")
async def list_files(request: Request, owner: Owner) -> FileCollection:
    db, account = owner
    return await attachments.collection(db, config(request), account, now())


@router.get("/files/{file_id}")
async def read_file(request: Request, owner: Owner, file_id: UUID) -> FileView:
    attachments.require_enabled(config(request))
    db, account = owner
    row = await attachments.owned(db, account, file_id)
    if row is None or not attachments.current(row, now()):
        raise service.missing()
    return attachments.view(row)


@router.post("/files/{file_id}/save")
async def save_file(request: Request, owner: Owner, file_id: UUID) -> FileView:
    attachments.require_enabled(config(request))
    db, account = owner
    row = await attachments.owned(db, account, file_id)
    if row is None or not attachments.current(row, now()):
        raise service.missing()
    return attachments.promote(row, now())


@router.patch("/files/{file_id}")
async def rename_file(
    request: Request, owner: Owner, file_id: UUID, body: FileLabel
) -> FileView:
    db, account = owner
    row = await attachments.owned(db, account, file_id)
    if row is None:
        raise service.missing()
    row.label, row.updated_at = body.title, now()
    return attachments.view(
        row,
        available=attachments.enabled(config(request))
        and attachments.current(row, now()),
    )


@router.get("/files/{file_id}/impact")
async def file_impact(owner: Owner, file_id: UUID) -> FileImpact:
    db, account = owner
    row = await attachments.owned(db, account, file_id)
    if row is None:
        raise service.missing()
    return await attachments.impact(db, row)


@router.get("/files/{file_id}/download")
async def download_file(request: Request, owner: Owner, file_id: UUID) -> Response:
    attachments.require_enabled(config(request))
    db, account = owner
    row = await attachments.owned(db, account, file_id, with_content=True)
    if row is None or not attachments.current(row, now()):
        raise service.missing()
    return Response(
        row.content,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename=\"download.{row.format}\"; filename*=UTF-8''{quote(row.filename, safe='')}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
        },
    )


@router.post("/files/{file_id}/preview")
async def preview_file(
    request: Request, owner: Owner, file_id: UUID, body: Selection
) -> FilePreview:
    attachments.require_enabled(config(request))
    db, account = owner
    row = await attachments.owned(db, account, file_id, with_content=True)
    if row is None or not attachments.current(row, now()):
        raise service.missing()
    return await attachments.preview(row, body)


@router.delete("/files/{file_id}", status_code=204)
async def delete_file(
    owner: Owner, file_id: UUID, draft_only: bool = False
) -> Response:
    db, account = owner
    row = await attachments.owned(db, account, file_id)
    if row is None:
        raise service.missing()
    if draft_only and row.scope == "library":
        raise IdentityError(
            409,
            "file_saved",
            "This file is saved to Library. Remove it from the draft without deleting it.",
        )
    await attachments.remove(db, row, now())
    return Response(status_code=204)


@router.post("/ai/context")
async def resolve_context(
    request: Request, owner: Owner, body: ResearchContext
) -> ContextLabel:
    db, account = owner
    try:
        return await research_tools.resolve(db, config(request), account, body, now())
    except (research_tools.ToolUnavailable, IdentityError):
        raise IdentityError(
            422,
            "context_unavailable",
            "Research context is unavailable. Remove or change it to continue.",
        ) from None


@router.get("/conversations")
async def conversations(owner: Owner) -> list[ConversationView]:
    db, account = owner
    return await service.list_conversations(db, account)


@router.post("/conversations", status_code=201)
async def new_conversation(request: Request, owner: Owner) -> ConversationView:
    require_fixture(request)
    db, account = owner
    return await service.create(db, account, now())


@router.patch("/conversations/{conversation_id}")
async def rename_conversation(
    owner: Owner, conversation_id: UUID, body: Rename
) -> ConversationView:
    db, account = owner
    row = await service.owned(db, account, conversation_id)
    row.title = body.title
    row.updated_at = now()
    return ConversationView.model_validate(row)


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(owner: Owner, conversation_id: UUID) -> Response:
    db, account = owner
    await db.delete(await service.owned(db, account, conversation_id))
    return Response(status_code=204)


@router.get("/conversations/{conversation_id}")
async def read_conversation(
    request: Request,
    owner: Owner,
    conversation_id: UUID,
    before: UUID | None = None,
    branch: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 30,
) -> History:
    db, account = owner
    await service.expire(db, account, now())
    row = await service.owned(db, account, conversation_id)
    return await service.history(db, row, config(request), now(), before, branch, limit)


@router.post("/conversations/{conversation_id}/messages", status_code=202)
async def ask(
    request: Request, owner: Owner, conversation_id: UUID, body: Ask, key: RequestKey
) -> RunView:
    require_fixture(request)
    db, account = owner
    await service.expire(db, account, now())
    row = await service.owned(db, account, conversation_id)
    return await service.start(db, account, row, key, now(), config(request), body=body)


@router.post(
    "/conversations/{conversation_id}/messages/{message_id}/edit", status_code=202
)
async def edit(
    request: Request,
    owner: Owner,
    conversation_id: UUID,
    message_id: UUID,
    body: Ask,
    key: RequestKey,
) -> RunView:
    require_fixture(request)
    db, account = owner
    await service.expire(db, account, now())
    row = await service.owned(db, account, conversation_id)
    return await service.start(
        db, account, row, key, now(), config(request), body=body, target=message_id
    )


@router.post(
    "/conversations/{conversation_id}/messages/{message_id}/regenerate", status_code=202
)
async def regenerate(
    request: Request,
    owner: Owner,
    conversation_id: UUID,
    message_id: UUID,
    key: RequestKey,
) -> RunView:
    require_fixture(request)
    db, account = owner
    await service.expire(db, account, now())
    row = await service.owned(db, account, conversation_id)
    return await service.start(
        db, account, row, key, now(), config(request), target=message_id
    )


@router.get("/ai/runs/{run_id}")
async def run_status(request: Request, owner: Owner, run_id: UUID) -> RunView:
    db, account = owner
    await service.expire(db, account, now())
    return await service.run_view(
        db, config(request), *(await service.get_run(db, account, run_id)), now()
    )


@router.post("/ai/runs/{run_id}/cancel")
async def cancel(request: Request, owner: Owner, run_id: UUID) -> RunView:
    db, account = owner
    await service.expire(db, account, now())
    run, response = await service.get_run(db, account, run_id)
    service.finish(run, "cancelled", now())
    return await service.run_view(db, config(request), run, response, now())


def event(
    name: str, view: RunView, delta: str | None = None, *, progress: str | None = None
) -> str:
    data = view.model_dump(mode="json")
    if delta is not None:
        data["delta"] = delta
    if progress:
        data["tool_status"] = progress
    return f"id: {view.revision}\nevent: {name}\ndata: {json.dumps(data, ensure_ascii=True)}\n\n"


async def checkpoint(
    request: Request,
    owner: UUID,
    run_id: UUID,
    *,
    delta: str = "",
    state: RunState | None = None,
    code: str | None = None,
    result: dict[str, object] | None = None,
) -> RunView:
    async with database(request).sessions.begin() as db:
        account, _ = await require_session(request, db, lock=True)
        if account.id != owner:
            raise service.missing()
        await service.expire(db, owner, now())
        run, response = await service.get_run(db, owner, run_id)
        if run.state == "running":
            if run.tool_result and "attachment" in run.tool_result:
                prompt = await db.get(Message, run.prompt_id)
                try:
                    if prompt is None or not prompt.attachment_refs:
                        raise attachments.unavailable()
                    await attachments.check(
                        db,
                        config(request),
                        owner,
                        run.conversation_id,
                        attachments.selections(prompt.attachment_refs),
                        now(),
                    )
                except IdentityError:
                    run.tool_result = {"attachment": True}
                    service.finish(run, "cancelled", now(), "attachment_unavailable")
                    return await service.run_view(
                        db, config(request), run, response, now()
                    )
            if delta:
                candidate = response.content + delta
                if len(candidate.encode("utf-8")) > service.MAX_OUTPUT_BYTES:
                    service.finish(run, "failed", now(), "output_limit")
                else:
                    response.content = candidate
                    run.revision += 1
            if state:
                run.tool_result = (
                    {"attachment": True}
                    if result is None
                    and run.tool_result
                    and "attachment" in run.tool_result
                    else result
                )
                service.finish(run, state, now(), code)
        return await service.run_view(db, config(request), run, response, now())


async def interrupted(request: Request, owner: UUID, run_id: UUID) -> None:
    # This can run after browser disconnect or sign-out. It only closes the
    # already claimed run and cannot revive a cancelled/deleted record.
    with CancelScope(shield=True):
        try:
            async with asyncio.timeout(3), database(request).sessions.begin() as db:
                # Use the same account lock as cancellation and stream checkpoints.
                await db.scalar(
                    select(Account.id).where(Account.id == owner).with_for_update()
                )
                await db.execute(
                    update(Run)
                    .where(
                        Run.owner_id == owner, Run.id == run_id, Run.state == "running"
                    )
                    .values(
                        state="failed",
                        failure_code="interrupted",
                        finished_at=now(),
                        revision=Run.revision + 1,
                    )
                )
        except (TimeoutError, SQLAlchemyError):
            # Its fixed lease will be expired by the next authorized read/start.
            pass


async def stream(
    request: Request,
    owner: UUID,
    run_id: UUID,
    initial: RunView,
    context: list[tuple[str, str]],
    summary: str,
    context_market: MarketCode | None,
    research_context: ResearchContext | None,
    selected_files: list[Selection],
) -> AsyncIterator[str]:
    try:
        yield event("run_started", initial)
        async with asyncio.timeout(service.STREAM_SECONDS):
            if selected_files:
                yield event("tool_status", initial, progress="Checking selected files…")
                async with database(request).sessions.begin() as db:
                    account, _ = await require_session(request, db, lock=True)
                    if account.id != owner:
                        raise service.missing()
                    run, _ = await service.get_run(db, owner, run_id)
                    if run.state != "running":
                        raise Stopped
                    rows = await attachments.check(
                        db,
                        config(request),
                        owner,
                        run.conversation_id,
                        selected_files,
                        now(),
                        with_content=True,
                    )
                if attachments.upload_slots.locked():
                    raise IdentityError(429, "attachment_busy", "Try again shortly.")
                async with attachments.upload_slots:
                    presentations: list[Presentation] = []
                    answer = await attachments.analyze(
                        rows, selected_files, presentations
                    )
                if research_context is not None or context_market is not None:
                    answer = (
                        "Local file preview only. Combined research-context interpretation requires authorized inference.\n\n"
                        + answer
                    )
                    if len(answer.encode("utf-8")) > service.MAX_OUTPUT_BYTES:
                        raise attachments.unavailable()
                view = await checkpoint(
                    request,
                    owner,
                    run_id,
                    state="completed",
                    result={
                        "attachment": True,
                        "answer": answer,
                        "presentation": presentations[0].model_dump(mode="json")
                        if presentations
                        else None,
                    },
                )
                yield event(view.state, view)
                return
            prompt = context[-1][1]
            if intents.previous_year(prompt) and research_context is None:
                result = await checkpoint(
                    request,
                    owner,
                    run_id,
                    delta="Which company and annual reporting period should I use? Select a company or start from its financial statement.",
                    state="completed",
                )
                yield event(result.state, result)
                return
            proposal = (
                intents.screen_proposal(prompt)
                if config(request).research_fixtures
                else None
            )
            if proposal is not None:
                view = await checkpoint(
                    request,
                    owner,
                    run_id,
                    delta="Review the proposed filters before opening Screener.",
                    state="completed",
                    result={"screen": proposal.model_dump(mode="json")},
                )
                yield event(view.state, view)
                return
            tool_context = research_context or (
                intents.search_context(prompt)
                if config(request).research_fixtures
                else None
            )
            if tool_context:
                async for update_event in research_stream(
                    request, owner, run_id, initial, tool_context, prompt
                ):
                    yield update_event
                return
            async for delta in FixtureProvider().stream(
                context, summary, context_market
            ):
                view = await checkpoint(request, owner, run_id, delta=delta)
                if view.state != "running":
                    yield event(view.state, view)
                    return
                yield event("text_delta", view, delta)
        result = await checkpoint(
            request, owner, run_id, state="completed", result={"educational": True}
        )
        yield event(result.state, result)
    except Stopped:
        try:
            result = await checkpoint(request, owner, run_id)
            yield event(result.state, result)
        except (IdentityError, SQLAlchemyError):
            return
    except IdentityError:
        # Do not emit file contents when the session/selection changes.
        if selected_files:
            try:
                view = await checkpoint(
                    request,
                    owner,
                    run_id,
                    state="failed",
                    code="attachment_unavailable",
                    result={"attachment": True},
                )
                yield event(view.state, view)
            except (IdentityError, SQLAlchemyError):
                pass
        return
    except Exception:
        try:
            result = await checkpoint(
                request, owner, run_id, state="failed", code="generation_failed"
            )
            yield event(result.state, result)
        except (IdentityError, SQLAlchemyError):
            return
    finally:
        await interrupted(request, owner, run_id)


class Stopped(Exception):
    pass


async def research_stream(
    request: Request,
    owner: UUID,
    run_id: UUID,
    initial: RunView,
    ctx: ResearchContext,
    prompt: str,
) -> AsyncIterator[str]:
    label = {
        "comparison": "Comparing selected companies…",
        "financials": "Checking financial statements…",
        "metric": "Checking financial metrics…",
        "compound": "Calculating…",
        "cagr": "Calculating…",
        "sip": "Calculating…",
        "return": "Calculating…",
    }.get(ctx.kind, "Checking research context…")
    yield event("tool_status", initial, progress=label)

    async def before_turn() -> None:
        view = await checkpoint(request, owner, run_id)
        if view.state != "running":
            raise Stopped

    async def execute(context: ResearchContext) -> research_tools.Result:
        async with database(request).sessions.begin() as db:
            account, _ = await require_session(request, db, lock=True)
            if account.id != owner:
                raise service.missing()
            await service.expire(db, owner, now())
            run, _ = await service.get_run(db, owner, run_id)
            if run.state != "running":
                raise Stopped
            return await research_tools.execute(
                db, config(request), owner, context, now()
            )

    if intents.asks_live(prompt, ctx):
        result = await checkpoint(
            request,
            owner,
            run_id,
            delta="Current market data is unavailable in this preview.",
            state="completed",
        )
    else:
        outcomes = await tool_loop.drive(
            tool_loop.fixture_turn(ctx), execute, ctx, before_turn=before_turn
        )
        if not outcomes:
            result = await checkpoint(
                request,
                owner,
                run_id,
                delta="No permitted evidence is available for this request. Check the context or try another question.",
                state="completed",
            )
        else:
            outcome = outcomes[0]
            result = await checkpoint(
                request,
                owner,
                run_id,
                state="completed",
                result={
                    "context": outcome.context.model_dump(mode="json"),
                    "proof": tool_loop.proof(outcome.result),
                    "presentation_proof": tool_loop.presentation_proof(outcome.result),
                    "period_end": outcome.result.period_end.isoformat()
                    if outcome.result.period_end
                    else None,
                },
            )
    yield event(result.state, result)


@router.get("/ai/runs/{run_id}/stream")
async def run_stream(request: Request, run_id: UUID) -> StreamingResponse:
    fixtures(request)
    context: list[tuple[str, str]] = []
    summary = ""
    context_market: MarketCode | None = None
    research_context = None
    selected_files: list[Selection] = []
    claimed = False
    async with database(request).sessions.begin() as db:
        account, _ = await require_session(request, db, lock=True)
        owner = account.id
        await service.expire(db, owner, now())
        run, response = await service.get_run(db, owner, run_id)
        if run.state == "queued":
            if not config(request).ai_fixtures:
                service.finish(run, "failed", now(), "ai_unavailable")
            else:
                rows = await service.messages(db, run.conversation_id)
                context, summary = service.input_history(rows, run.prompt_id)
                prompt = next(row for row in rows if row.id == run.prompt_id)
                selected_files = attachments.selections(prompt.attachment_refs)
                if prompt.research_context:
                    research_context = tool_loop.context_type.validate_python(
                        prompt.research_context
                    )
                context_market = cast(
                    MarketCode | None,
                    next(row.context_market for row in rows if row.id == run.prompt_id),
                )
                run.state = "running"
                run.revision += 1
                run.expires_at = now() + timedelta(seconds=service.LEASE_SECONDS)
                claimed = True
        initial = await service.run_view(db, config(request), run, response, now())

    async def snapshot() -> AsyncIterator[str]:
        yield event(
            "snapshot" if initial.state in ACTIVE_STATES else initial.state, initial
        )

    return StreamingResponse(
        stream(
            request,
            owner,
            run_id,
            initial,
            context,
            summary,
            context_market,
            research_context,
            selected_files,
        )
        if claimed
        else snapshot(),
        media_type="text/event-stream",
        headers={"Cache-Control": "private, no-store", "X-Accel-Buffering": "no"},
    )
