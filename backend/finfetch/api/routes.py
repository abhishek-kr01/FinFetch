from typing import cast

from fastapi import APIRouter, Request
from starlette.responses import JSONResponse

from finfetch.api.contracts import Capabilities, Health, Problem
from finfetch.db import Database

root_health = APIRouter(tags=["health"])
api = APIRouter(prefix="/api/v1")


@root_health.get("/health/live")
async def liveness() -> Health:
    return Health(status="ok")


@root_health.get(
    "/health/ready", response_model=Health, responses={503: {"model": Problem}}
)
async def readiness(request: Request) -> Health | JSONResponse:
    database = cast(Database, request.app.state.database)
    if await database.ready():
        return Health(status="ready")
    error = Problem(
        code="not_ready",
        message="The service is not ready.",
        request_id=request.state.request_id,
    )
    return JSONResponse(error.model_dump(exclude_none=True), status_code=503)


api.include_router(root_health)


@api.get("/capabilities", tags=["capabilities"])
async def capabilities() -> Capabilities:
    return Capabilities()
