"""Owned, bounded conversation state and durable run reservations."""

import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from typing import Literal, cast
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.ai import attachments, intents, research_tools, tool_loop
from finfetch.ai.contracts import (
    Ask,
    ConversationView,
    History,
    MessageView,
    RunState,
    RunView,
    fixture_context,
)
from finfetch.ai.models import ACTIVE_STATES, Conversation, Message, Run, Usage
from finfetch.ai.presentation import Presentation, Suggestion
from finfetch.ai.research_context import (
    CalculatorContext,
    CompareContext,
    ContextLabel,
    ListingChoice,
    ListingContext,
    ResearchContext,
)
from finfetch.identity.service import IdentityError
from finfetch.market.contracts import CatalogScope, MarketCode, Operation
from finfetch.market.fixtures import dataset_id
from finfetch.market.models import Dataset
from finfetch.market.research_contracts import StatementKind
from finfetch.market.screen_contracts import ScreenSpec
from finfetch.market.service import CatalogUnavailable, require_catalog_right
from finfetch.settings import Settings

MAX_CONVERSATIONS = 50
MAX_MESSAGES = 200
MAX_INPUT_BYTES = 8192
MAX_OUTPUT_BYTES = 4096
RESERVED_TOKENS = MAX_INPUT_BYTES + 1024
STREAM_SECONDS = 35
LEASE_SECONDS = 45


def missing() -> IdentityError:
    return IdentityError(404, "not_found", "Conversation or message not found.")


def unavailable() -> IdentityError:
    return IdentityError(
        503, "ai_unavailable", "AI is unavailable. Your history remains readable."
    )


async def owned(db: AsyncSession, owner: UUID, conversation_id: UUID) -> Conversation:
    row = await db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id, Conversation.owner_id == owner
        )
    )
    if row is None:
        raise missing()
    return row


async def list_conversations(db: AsyncSession, owner: UUID) -> list[ConversationView]:
    rows = await db.scalars(
        select(Conversation)
        .where(Conversation.owner_id == owner)
        .order_by(Conversation.updated_at.desc(), Conversation.id)
        .limit(MAX_CONVERSATIONS)
    )
    return [ConversationView.model_validate(row) for row in rows]


async def create(db: AsyncSession, owner: UUID, at: datetime) -> ConversationView:
    count = await db.scalar(
        select(func.count())
        .select_from(Conversation)
        .where(Conversation.owner_id == owner)
    )
    if count is not None and count >= MAX_CONVERSATIONS:
        raise IdentityError(
            409, "conversation_limit", "Delete a conversation before creating another."
        )
    row = Conversation(
        owner_id=owner, title="New conversation", created_at=at, updated_at=at
    )
    db.add(row)
    await db.flush()
    return ConversationView.model_validate(row)


async def messages(db: AsyncSession, conversation_id: UUID) -> list[Message]:
    return list(
        await db.scalars(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.position)
            .limit(MAX_MESSAGES)
        )
    )


def branch(rows: list[Message], head: UUID | None = None) -> list[Message]:
    if not rows:
        if head is not None:
            raise missing()
        return []
    by_id = {row.id: row for row in rows}
    current: UUID | None = head or rows[-1].id
    chain: list[Message] = []
    while current is not None:
        row = by_id.get(current)
        if row is None or len(chain) >= MAX_MESSAGES:
            raise missing()
        chain.append(row)
        current = row.parent_id
    return list(reversed(chain))


async def run_view(
    db: AsyncSession, settings: Settings, run: Run, response: Message, at: datetime
) -> RunView:
    content = response.content
    proposal = None
    choices: list[ListingChoice] = []
    presentation = None
    suggestions: list[Suggestion] = []
    can_export = can_save = False
    stored = run.tool_result
    if stored and "attachment" in stored:
        prompt = await db.get(Message, run.prompt_id)
        try:
            if prompt is None or not prompt.attachment_refs:
                raise attachments.unavailable()
            await attachments.check(
                db,
                settings,
                run.owner_id,
                run.conversation_id,
                attachments.selections(prompt.attachment_refs),
                at,
            )
            content = str(stored.get("answer", ""))
            if stored.get("presentation") and run.state == "completed":
                presentation = Presentation.model_validate(stored["presentation"])
                can_save = can_export = True
        except IdentityError:
            content = (
                "File expired, deleted or unavailable. Re-attach a file to ask again."
            )
    elif stored and "educational" in stored:
        prompt = await db.get(Message, run.prompt_id)
        if (
            settings.ai_fixtures
            and run.state == "completed"
            and prompt
            and prompt.context_market is None
        ):
            can_save = can_export = True
            suggestions = [
                Suggestion(question=text)
                for text in (
                    "How do revenue and profit differ?",
                    "How do I read financial statements?",
                    "What does compound interest mean?",
                )
            ]
    elif stored and "screen" in stored:
        if settings.ai_fixtures and settings.research_fixtures:
            proposal = ScreenSpec.model_validate(stored["screen"])
    elif stored:
        content = "Research evidence is no longer available. Start a new request to check eligible data."
        try:
            async with db.begin_nested():
                ctx = tool_loop.context_type.validate_python(stored["context"])
                result = await research_tools.execute(
                    db, settings, run.owner_id, ctx, at
                )
                if tool_loop.proof(result) == stored["proof"]:
                    content = tool_loop.display(result)
                    choices = list(result.choices)
                    if result.presentation is not None and tool_loop.presentation_proof(
                        result
                    ) == stored.get("presentation_proof"):
                        presentation = result.presentation
                        can_save = run.state == "completed"
                        can_export = can_save and await export_allowed(
                            db, settings, ctx, result
                        )
                        suggestions = followups(ctx) if can_save else []
        except (
            ValidationError,
            research_tools.ToolUnavailable,
            SQLAlchemyError,
            tool_loop.ToolLimit,
        ):
            pass
    return RunView(
        id=run.id,
        conversation_id=run.conversation_id,
        prompt_id=run.prompt_id,
        response_id=run.response_id,
        state=cast(RunState, run.state),
        failure_code=run.failure_code,
        created_at=run.created_at,
        finished_at=run.finished_at,
        revision=run.revision,
        content=content,
        screen_proposal=proposal,
        choices=choices,
        presentation=presentation,
        suggestions=suggestions,
        can_export=can_export,
        can_save=can_save,
        saved=run.saved_at is not None,
    )


async def export_allowed(
    db: AsyncSession,
    settings: Settings,
    ctx: ResearchContext,
    result: research_tools.Result,
) -> bool:
    if isinstance(ctx, CalculatorContext):
        return settings.ai_fixtures
    if not isinstance(ctx, (ListingContext, CompareContext)):
        return False
    markets = (
        {ctx.market}
        if isinstance(ctx, ListingContext)
        else {item.market for item in ctx.spec.listings}
    )
    ids = {dataset_id(market) for market in markets} | {
        source.dataset_id for source in result.sources
    }
    try:
        for id_ in sorted(ids):
            dataset = await db.get(Dataset, id_)
            if dataset is None or dataset.feed_scope != "synthetic":
                return False
            await require_catalog_right(
                db,
                settings,
                CatalogScope(id_, cast(MarketCode, dataset.market_code)),
                Operation.EXPORT,
                capability=dataset.capability,
                lock=True,
            )
    except CatalogUnavailable:
        return False
    return True


def followups(ctx: ResearchContext) -> list[Suggestion]:
    if isinstance(ctx, ListingContext):
        statements: tuple[tuple[str, StatementKind], ...] = (
            ("Show the annual income statement.", "income"),
            ("Show the annual balance sheet.", "balance"),
            ("Show the annual cash flow statement.", "cash-flow"),
        )
        return [
            Suggestion(
                question=question,
                context=ListingContext(
                    kind="financials",
                    market=ctx.market,
                    instrument_id=ctx.instrument_id,
                    statement=statement,
                ),
            )
            for question, statement in statements
        ]
    return []


async def expire(db: AsyncSession, owner: UUID, at: datetime) -> None:
    await db.execute(
        update(Run)
        .where(
            Run.owner_id == owner, Run.state.in_(ACTIVE_STATES), Run.expires_at <= at
        )
        .values(
            state="failed",
            failure_code="interrupted",
            finished_at=at,
            revision=Run.revision + 1,
        )
    )


async def get_run(db: AsyncSession, owner: UUID, run_id: UUID) -> tuple[Run, Message]:
    row = (
        await db.execute(
            select(Run, Message)
            .join(Message, Message.id == Run.response_id)
            .where(Run.id == run_id, Run.owner_id == owner)
        )
    ).one_or_none()
    if row is None:
        raise missing()
    return row[0], row[1]


async def active(
    db: AsyncSession, settings: Settings, owner: UUID, at: datetime
) -> RunView | None:
    row = (
        await db.execute(
            select(Run, Message)
            .join(Message, Message.id == Run.response_id)
            .where(Run.owner_id == owner, Run.state.in_(ACTIVE_STATES))
        )
    ).one_or_none()
    return await run_view(db, settings, *row, at) if row else None


async def history(
    db: AsyncSession,
    conversation: Conversation,
    settings: Settings,
    at: datetime,
    before: UUID | None,
    head: UUID | None,
    limit: int,
) -> History:
    chain = branch(await messages(db, conversation.id), head)
    end = len(chain)
    if before is not None:
        end = next((index for index, row in enumerate(chain) if row.id == before), -1)
        if end < 0:
            raise missing()
    subset = chain[max(0, end - limit) : end]
    runs = {
        run.response_id: run
        for run in await db.scalars(
            select(Run).where(Run.response_id.in_([row.id for row in subset]))
        )
    }
    views = []
    for row in subset:
        run = (
            await run_view(db, settings, runs[row.id], row, at)
            if row.id in runs
            else None
        )
        research: ContextLabel | None = None
        reference = None
        if row.research_context:
            try:
                async with db.begin_nested():
                    reference = tool_loop.context_type.validate_python(
                        row.research_context
                    )
                    research = await research_tools.resolve(
                        db, settings, conversation.owner_id, reference, at
                    )
            except (
                ValidationError,
                research_tools.ToolUnavailable,
                IdentityError,
                SQLAlchemyError,
            ):
                reference = None
                research = ContextLabel(label="Research context unavailable")
        views.append(
            MessageView(
                id=row.id,
                role=cast(Literal["user", "assistant"], row.role),
                content=run.content if run else row.content,
                created_at=row.created_at,
                parent_id=row.parent_id,
                replaces_id=row.replaces_id,
                context=fixture_context(cast(MarketCode, row.context_market))
                if row.context_market
                else None,
                research=research,
                research_context=reference,
                run=run,
                attachments=await attachments.message_views(
                    db,
                    settings,
                    conversation.owner_id,
                    conversation.id,
                    row.attachment_refs,
                    at,
                ),
            )
        )
    return History(
        conversation=ConversationView.model_validate(conversation),
        messages=views,
        next_before=subset[0].id if subset and end > limit else None,
        branch=chain[-1].id if chain else None,
    )


async def reserve(db: AsyncSession, owner: UUID, at: datetime) -> None:
    minute = at.astimezone(UTC).replace(second=0, microsecond=0)
    day = minute.replace(hour=0, minute=0)
    # Global and owned reservations share a transaction. Deleting conversations cannot
    # reset the budget, and the account's counters disappear with account purge.
    for scope, account, rpm, rpd in (
        ("fixture", None, 30, 200),
        (str(owner), owner, 4, 30),
    ):
        await db.execute(
            insert(Usage)
            .values(
                scope=scope,
                owner_id=account,
                minute_start=minute,
                day_start=day,
                minute_requests=0,
                day_requests=0,
                minute_tokens=0,
                day_tokens=0,
            )
            .on_conflict_do_nothing(index_elements=[Usage.scope])
        )
        row = await db.get(Usage, scope, with_for_update=True)
        assert row is not None
        if row.minute_start < minute:
            row.minute_start, row.minute_requests, row.minute_tokens = minute, 0, 0
        if row.day_start < day:
            row.day_start, row.day_requests, row.day_tokens = day, 0, 0
        if (
            row.day_requests >= rpd
            or row.day_tokens + RESERVED_TOKENS > rpd * RESERVED_TOKENS
        ):
            raise IdentityError(
                429,
                "ai_quota",
                "Daily usage limit reached. Try again after midnight UTC.",
                max(1, int((day + timedelta(days=1) - at).total_seconds()) + 1),
            )
        if (
            row.minute_requests >= rpm
            or row.minute_tokens + RESERVED_TOKENS > rpm * RESERVED_TOKENS
        ):
            raise IdentityError(
                429,
                "ai_quota",
                "Usage limit reached. Try again shortly.",
                max(1, int((minute + timedelta(minutes=1) - at).total_seconds()) + 1),
            )
        row.minute_requests += 1
        row.day_requests += 1
        row.minute_tokens += RESERVED_TOKENS
        row.day_tokens += RESERVED_TOKENS


async def start(
    db: AsyncSession,
    owner: UUID,
    conversation: Conversation,
    key: UUID,
    at: datetime,
    settings: Settings,
    *,
    body: Ask | None = None,
    target: UUID | None = None,
) -> RunView:
    payload = {
        "conversation": str(conversation.id),
        "target": str(target),
        "body": body.model_dump(
            mode="json", exclude={"research_context", "attachments"}
        )
        if body
        else None,
    }
    if body and body.research_context:
        assert isinstance(payload["body"], dict)
        payload["body"]["research_context"] = body.research_context.model_dump(
            mode="json"
        )
    if body and body.attachments:
        assert isinstance(payload["body"], dict)
        payload["body"]["attachments"] = [
            item.model_dump(mode="json") for item in body.attachments
        ]
    fingerprint = hashlib.sha256(
        json.dumps(payload, sort_keys=True).encode()
    ).hexdigest()
    previous = await db.scalar(
        select(Run).where(Run.owner_id == owner, Run.request_key == key)
    )
    if previous is not None:
        if previous.request_hash != fingerprint:
            raise IdentityError(
                409, "idempotency_conflict", "This request key was already used."
            )
        pair = await get_run(db, owner, previous.id)
        return await run_view(db, settings, *pair, at)
    await expire(db, owner, at)
    if await active(db, settings, owner, at):
        raise IdentityError(
            409, "run_active", "Stop or finish the current response first."
        )
    rows = await messages(db, conversation.id)
    if (
        body
        and not target
        and not body.attachments
        and intents.previous_year(body.content)
    ):
        # Only the immediately preceding owned, verified annual statement
        # establishes the fiscal period. Missing or ambiguous context abstains.
        selected_context = body.research_context
        body = body.model_copy(
            update={"research_context": None, "context_market": None}
        )
        prior = rows[-1] if rows else None
        if prior and prior.role == "assistant":
            previous_run = await db.scalar(
                select(Run).where(Run.response_id == prior.id, Run.owner_id == owner)
            )
            if previous_run and previous_run.tool_result:
                stored = previous_run.tool_result
                view = await run_view(db, settings, previous_run, prior, at)
                if (
                    view.presentation
                    and stored.get("period_end")
                    and stored.get("context")
                ):
                    ctx = tool_loop.context_type.validate_python(stored["context"])
                    if (
                        isinstance(ctx, ListingContext)
                        and ctx.kind in ("company", "financials")
                        and ctx.cadence == "annual"
                        and (selected_context is None or selected_context == ctx)
                    ):
                        end = date.fromisoformat(stored["period_end"])
                        try:
                            earlier = end.replace(year=end.year - 1)
                        except ValueError:
                            earlier = end.replace(year=end.year - 1, day=28)
                        body = body.model_copy(
                            update={
                                "research_context": ctx.model_copy(
                                    update={"period_end": earlier}
                                ),
                                "context_market": None,
                            }
                        )
    selected = next((row for row in rows if row.id == target), None) if target else None
    if target is not None and (
        selected is None or selected.role != ("user" if body else "assistant")
    ):
        raise missing()
    if body is None and selected is None:
        raise missing()
    if len(rows) + (2 if body else 1) > MAX_MESSAGES:
        raise IdentityError(
            409, "history_limit", "Start a new conversation to continue."
        )
    if body and body.research_context is not None:
        try:
            await research_tools.resolve(db, settings, owner, body.research_context, at)
        except (research_tools.ToolUnavailable, IdentityError):
            raise IdentityError(
                422,
                "context_unavailable",
                "Research context is unavailable. Remove or change it to continue.",
            ) from None
    original = None
    if body is None:
        assert selected is not None
        original = next(
            (
                row
                for row in rows
                if row.id == selected.parent_id and row.role == "user"
            ),
            None,
        )
        if original is None:
            raise missing()
    selected_files = (
        body.attachments
        if body
        else attachments.selections(original.attachment_refs if original else None)
    )
    await attachments.check(
        db, settings, owner, conversation.id, selected_files, at, touch=True
    )
    await reserve(db, owner, at)
    position = rows[-1].position + 1 if rows else 1
    if body:
        prompt = Message(
            id=uuid4(),
            conversation_id=conversation.id,
            position=position,
            role="user",
            content=body.content,
            context_market=body.context_market,
            research_context=body.research_context.model_dump(mode="json")
            if body.research_context
            else None,
            attachment_refs=[item.model_dump(mode="json") for item in selected_files]
            if selected_files
            else None,
            created_at=at,
            parent_id=selected.parent_id
            if selected
            else (rows[-1].id if rows else None),
            replaces_id=selected.id if selected else None,
        )
        db.add(prompt)
        await db.flush()
        position += 1
        if not rows and conversation.title == "New conversation":
            conversation.title = (
                " ".join(body.content.split())[:80] or "New conversation"
            )
    else:
        assert original is not None
        prompt = original
    response = Message(
        id=uuid4(),
        conversation_id=conversation.id,
        position=position,
        role="assistant",
        content="",
        parent_id=prompt.id,
        replaces_id=selected.id if selected and body is None else None,
        created_at=at,
    )
    db.add(response)
    await db.flush()
    run = Run(
        owner_id=owner,
        conversation_id=conversation.id,
        prompt_id=prompt.id,
        response_id=response.id,
        request_key=key,
        request_hash=fingerprint,
        state="queued",
        created_at=at,
        expires_at=at + timedelta(seconds=LEASE_SECONDS),
        reserved_tokens=RESERVED_TOKENS,
        tool_result={"attachment": True} if selected_files else None,
    )
    db.add(run)
    conversation.updated_at = at
    await db.flush()
    return await run_view(db, settings, run, response, at)


def input_history(
    rows: list[Message], prompt: UUID
) -> tuple[list[tuple[str, str]], str]:
    """Preserve selected lineage, recent turns and a bounded local navigation summary."""
    chain = branch(rows, prompt)
    recent: list[tuple[str, str]] = []
    total = 0
    for row in reversed(chain[-12:]):
        size = len(row.content.encode("utf-8")) + 32
        if total + size > MAX_INPUT_BYTES - 512:
            break
        recent.append((row.role, row.content))
        total += size
    recent.reverse()
    earlier = chain[: len(chain) - len(recent)]
    summary = " ".join(row.content[:100] for row in earlier[-4:] if row.role == "user")[
        :120
    ]
    return recent, summary


def finish(run: Run, state: RunState, at: datetime, code: str | None = None) -> None:
    if run.state in ACTIVE_STATES:
        run.state = state
        run.finished_at = at
        run.failure_code = code
        run.revision += 1
