from datetime import UTC, datetime
from typing import Literal, cast
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from finfetch.admin.models import AuditEvent, FeedbackEntry
from finfetch.admin.recovery import CLEANUP_KIND, retry_candidate
from finfetch.ai.attachment_contracts import GLOBAL_BYTES, GLOBAL_FILES
from finfetch.ai.models import Attachment, Usage
from finfetch.db import Job
from finfetch.identity.models import PURGE_KIND
from finfetch.market.maintenance import JOB_KINDS
from finfetch.settings import Settings

JobState = Literal["pending", "running", "succeeded", "failed"]
FeedbackCategory = Literal["accessibility", "accounts", "research", "library", "other"]
KINDS = (*JOB_KINDS, PURGE_KIND, CLEANUP_KIND)
FAILURES = {
    "provider_budget": "Waiting for the provider request budget",
    "provider_throttled": "Provider rate limit reached",
    "provider_unavailable": "Provider unavailable",
    "provider_timeout": "Provider request timed out",
    "provider_connection": "Provider connection failed",
    "provider_access_denied": "Provider denied access",
    "retry_after_outside_limit": "Provider retry window requires review",
    "rights_unavailable": "Current source permissions do not allow this job",
    "attempts_exhausted": "Attempts exhausted",
    "invalid_job": "Unsupported job or parameters",
    "invalid_news_feed": "Source feed format failed validation",
    "invalid_news_items": "Source items failed validation",
    "invalid_source_metadata": "Source metadata failed validation",
    "calendar_requires_review": "Market calendar requires review",
    "unverified_report_metadata": "Report metadata requires verification",
    "invalid_response": "Provider response failed validation",
    "response_too_large": "Provider response exceeds the permitted size",
    "source_storage_retry": "Storage temporarily unavailable",
    "catalog_storage_retry": "Catalog storage temporarily unavailable",
    "sec_storage_retry": "Filing storage temporarily unavailable",
    "alert_evaluation_retry": "Alert evaluation deferred",
    "alert_evaluation_failed": "Alert evaluation failed",
    "cleanup_retry": "Cleanup interrupted; retry is bounded",
}


class JobRow(BaseModel):
    id: UUID
    kind: str
    state: JobState
    attempts: int
    next_at: datetime | None
    lease_expired: bool
    reason: str | None
    manual_retries: int
    can_retry: bool


class JobPage(BaseModel):
    items: list[JobRow]
    counts: dict[JobState, int]
    total: int


class FeedbackRow(BaseModel):
    category: FeedbackCategory
    created_at: datetime


class AuditRow(BaseModel):
    action: str
    target_kind: str
    reason: str
    created_at: datetime


class Overview(BaseModel):
    checked_at: datetime
    ready: bool
    jobs: dict[JobState, int]
    ai_enabled: bool
    fixture_requests_today: int
    fixture_tokens_reserved_today: int
    storage_bytes: int
    storage_files: int
    storage_byte_limit: int = GLOBAL_BYTES
    storage_file_limit: int = GLOBAL_FILES
    feedback: list[FeedbackRow]
    audit: list[AuditRow]


async def counts(db: AsyncSession) -> dict[JobState, int]:
    result: dict[JobState, int] = {}
    by_state = dict(
        (
            await db.execute(
                select(Job.state, func.count())
                .where(Job.kind.in_(KINDS))
                .group_by(Job.state)
            )
        ).all()
    )
    for state in ("pending", "running", "succeeded", "failed"):
        result[state] = by_state.get(state, 0)
    return result


async def jobs(
    db: AsyncSession, at: datetime, state: JobState | None, offset: int, limit: int
) -> JobPage:
    totals = await counts(db)
    statement = select(
        Job.admin_ref,
        Job.kind,
        Job.state,
        Job.attempts,
        Job.run_at,
        Job.lease_until,
        Job.failure_code,
        Job.manual_retries,
    ).where(Job.kind.in_(KINDS))
    if state is not None:
        statement = statement.where(Job.state == state)
    rows = (
        await db.execute(
            statement.order_by(Job.run_at.desc(), Job.job_key)
            .offset(offset)
            .limit(limit)
        )
    ).all()
    return JobPage(
        items=[
            JobRow(
                id=ref,
                kind=kind,
                state=cast(JobState, status),
                attempts=attempts,
                next_at=scheduled if status == "pending" else None,
                lease_expired=status == "running" and (lease is None or lease <= at),
                reason=FAILURES.get(code, "Other recorded failure") if code else None,
                manual_retries=retries,
                can_retry=retry_candidate(kind, status, code, retries),
            )
            for ref, kind, status, attempts, scheduled, lease, code, retries in rows
        ],
        counts=totals,
        total=totals[state] if state else sum(totals.values()),
    )


async def overview(
    db: AsyncSession, settings: Settings, at: datetime, ready: bool
) -> Overview:
    usage = await db.get(Usage, "fixture")
    today = at.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    active = usage if usage and usage.day_start == today else None
    files, size = (
        await db.execute(
            select(
                func.count(Attachment.id),
                func.coalesce(func.sum(Attachment.size_bytes), 0),
            )
        )
    ).one()
    feedback = (
        await db.execute(
            select(FeedbackEntry.category, FeedbackEntry.created_at)
            .order_by(FeedbackEntry.created_at.desc(), FeedbackEntry.id)
            .limit(5)
        )
    ).all()
    audit = (
        await db.execute(
            select(
                AuditEvent.action,
                AuditEvent.target_kind,
                AuditEvent.reason,
                AuditEvent.created_at,
            )
            .order_by(AuditEvent.created_at.desc(), AuditEvent.id)
            .limit(5)
        )
    ).all()
    return Overview(
        checked_at=at,
        ready=ready,
        jobs=await counts(db),
        ai_enabled=settings.ai_fixtures,
        fixture_requests_today=active.day_requests if active else 0,
        fixture_tokens_reserved_today=active.day_tokens if active else 0,
        storage_bytes=size,
        storage_files=files,
        feedback=[
            FeedbackRow(category=cast(FeedbackCategory, category), created_at=created)
            for category, created in feedback
        ],
        audit=[
            AuditRow(action=action, target_kind=kind, reason=reason, created_at=created)
            for action, kind, reason, created in audit
        ],
    )
