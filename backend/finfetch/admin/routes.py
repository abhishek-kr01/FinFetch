from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select

from finfetch.admin import accounts, cleanup, data, operations, recovery
from finfetch.admin.access import Operator, require_enabled
from finfetch.admin.models import FeedbackEntry
from finfetch.identity.security import now
from finfetch.identity.service import (
    IdentityError,
    config,
    database,
    protect,
    require_session,
    throttle,
)

router = APIRouter(tags=["local administration"])
Offset = Annotated[int, Query(ge=0, le=10_000)]
Limit = Annotated[int, Query(ge=1, le=25)]


class Revocation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Literal["account_support", "session_security"]


class DatasetChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    reason: Literal["rights_reviewed", "data_quality", "operational_review"]
    enabled: bool
    previous: bool

    @model_validator(mode="after")
    def match_reason(self) -> "DatasetChange":
        if self.enabled != (self.reason == "rights_reviewed"):
            raise ValueError("Reason must match the change.")
        return self


class ProductFeedback(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: operations.FeedbackCategory


class ProviderChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    enabled: bool
    previous: bool
    reason: Literal["provider_outage", "rights_reviewed"]

    @model_validator(mode="after")
    def matching_reason(self) -> "ProviderChange":
        if self.enabled != (self.reason == "rights_reviewed"):
            raise ValueError("Reason must match provider change.")
        return self


class QuotaChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    minute: int | None = Field(ge=1, le=10_000)
    day: int | None = Field(ge=1, le=10_000)
    previous_minute: int | None = Field(ge=1, le=10_000)
    previous_day: int | None = Field(ge=1, le=10_000)
    reason: Literal["quota_review"]


class JobRetry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    attempts: int = Field(ge=0, le=100)
    reason: Literal["recovery_review"]


class CleanupSchedule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Literal["retention_cleanup"]


@router.get("/admin/access")
async def access(operator: Operator) -> dict[str, bool]:
    return {"allowed": True}


@router.get("/admin/overview")
async def overview(request: Request, operator: Operator) -> operations.Overview:
    db, _ = operator
    return await operations.overview(
        db, config(request), now(), await database(request).ready()
    )


@router.get("/admin/accounts")
async def users(
    operator: Operator,
    q: Annotated[str, Query(max_length=80)] = "",
    offset: Offset = 0,
    limit: Limit = 15,
) -> accounts.AccountsPage:
    db, _ = operator
    return await accounts.list_accounts(db, q.strip(), offset, limit)


@router.get("/admin/accounts/{account_id}")
async def user(operator: Operator, account_id: UUID) -> accounts.AccountDetail:
    db, _ = operator
    return await accounts.details(db, account_id)


@router.post("/admin/accounts/{account_id}/revoke-sessions")
async def revoke_sessions(
    request: Request, operator: Operator, account_id: UUID, body: Revocation
) -> dict[str, int]:
    db, actor = operator
    return {
        "revoked": await accounts.revoke(
            db, actor, account_id, body.reason, request.state.request_id
        )
    }


@router.get("/admin/data")
async def providers(
    request: Request, operator: Operator, offset: Offset = 0, limit: Limit = 15
) -> data.DataView:
    db, _ = operator
    return await data.view(db, config(request), now(), offset, limit)


@router.patch("/admin/datasets/{dataset_id}", status_code=204)
async def toggle(
    request: Request, operator: Operator, dataset_id: UUID, body: DatasetChange
) -> Response:
    db, actor = operator
    await data.toggle(
        db,
        config(request),
        actor,
        dataset_id,
        body.enabled,
        body.previous,
        body.reason,
        request.state.request_id,
    )
    return Response(status_code=204)


@router.get("/admin/jobs")
async def jobs(
    operator: Operator,
    state: operations.JobState | None = None,
    offset: Offset = 0,
    limit: Limit = 15,
) -> operations.JobPage:
    db, _ = operator
    return await operations.jobs(db, now(), state, offset, limit)


@router.patch("/admin/providers/{provider}", status_code=204)
async def change_provider(
    request: Request, operator: Operator, provider: str, body: ProviderChange
) -> Response:
    db, actor = operator
    await recovery.suspend_provider(
        db,
        config(request),
        actor,
        provider,
        body.enabled,
        body.previous,
        body.reason,
        request.state.request_id,
    )
    return Response(status_code=204)


@router.patch("/admin/providers/{provider}/quota", status_code=204)
async def change_quota(
    request: Request, operator: Operator, provider: str, body: QuotaChange
) -> Response:
    db, actor = operator
    await recovery.change_budget(
        db,
        actor,
        provider,
        body.minute,
        body.day,
        body.previous_minute,
        body.previous_day,
        request.state.request_id,
    )
    return Response(status_code=204)


@router.post("/admin/jobs/{job_id}/retry")
async def retry(
    request: Request, operator: Operator, job_id: UUID, body: JobRetry
) -> dict[str, bool]:
    db, actor = operator
    return {
        "queued": await recovery.retry_job(
            db,
            config(request),
            actor,
            job_id,
            body.attempts,
            request.state.request_id,
        )
    }


@router.post("/admin/cleanup")
async def schedule_cleanup(
    request: Request, operator: Operator, body: CleanupSchedule
) -> dict[str, bool]:
    db, actor = operator
    return {"queued": await cleanup.schedule(db, actor, request.state.request_id)}


@router.post("/feedback", status_code=204)
async def feedback(request: Request, body: ProductFeedback) -> Response:
    require_enabled(request)
    protect(request)
    async with database(request).sessions.begin() as db:
        account, _ = await require_session(request, db)
        owner = account.id
    await throttle(request, "local_feedback", str(owner), maximum=5)
    async with database(request).sessions.begin() as db:
        account, _ = await require_session(request, db, lock=True)
        if account.id != owner:
            raise IdentityError(
                403, "request_not_allowed", "Refresh the page and try again."
            )
        count = (
            await db.scalar(
                select(func.count())
                .select_from(FeedbackEntry)
                .where(FeedbackEntry.owner_id == account.id)
            )
            or 0
        )
        if count >= 20:
            raise IdentityError(409, "feedback_limit", "Local feedback limit reached.")
        db.add(
            FeedbackEntry(owner_id=account.id, category=body.category, created_at=now())
        )
    return Response(status_code=204)
