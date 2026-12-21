"""Owned, bounded conversation state and durable run reservations."""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Literal, cast
from uuid import UUID, uuid4

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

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
from finfetch.identity.service import IdentityError
from finfetch.market.contracts import MarketCode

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


def run_view(run: Run, response: Message) -> RunView:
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
        content=response.content,
    )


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


async def active(db: AsyncSession, owner: UUID) -> RunView | None:
    row = (
        await db.execute(
            select(Run, Message)
            .join(Message, Message.id == Run.response_id)
            .where(Run.owner_id == owner, Run.state.in_(ACTIVE_STATES))
        )
    ).one_or_none()
    return run_view(row[0], row[1]) if row else None


async def history(
    db: AsyncSession,
    conversation: Conversation,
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
    return History(
        conversation=ConversationView.model_validate(conversation),
        messages=[
            MessageView(
                id=row.id,
                role=cast(Literal["user", "assistant"], row.role),
                content=row.content,
                created_at=row.created_at,
                parent_id=row.parent_id,
                replaces_id=row.replaces_id,
                context=fixture_context(cast(MarketCode, row.context_market))
                if row.context_market
                else None,
                run=run_view(runs[row.id], row) if row.id in runs else None,
            )
            for row in subset
        ],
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
    *,
    body: Ask | None = None,
    target: UUID | None = None,
) -> RunView:
    payload = {
        "conversation": str(conversation.id),
        "target": str(target),
        "body": body.model_dump(mode="json") if body else None,
    }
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
        return run_view(*pair)
    await expire(db, owner, at)
    if await active(db, owner):
        raise IdentityError(
            409, "run_active", "Stop or finish the current response first."
        )
    rows = await messages(db, conversation.id)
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
    )
    db.add(run)
    conversation.updated_at = at
    await db.flush()
    return run_view(run, response)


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
