import logging
from collections.abc import Mapping
from http import HTTPStatus
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from finfetch.api.contracts import Problem

logger = logging.getLogger("finfetch.http")


def problem(
    status: int,
    request_id: str,
    code: str,
    message: str,
    *,
    fields: dict[str, str] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    body = Problem(
        code=code, message=message, request_id=request_id, field_errors=fields
    )
    return JSONResponse(
        body.model_dump(exclude_none=True), status_code=status, headers=headers
    )


def register_errors(app: FastAPI) -> None:
    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        try:
            status = HTTPStatus(exc.status_code)
        except ValueError:
            status = None
        return problem(
            exc.status_code,
            request.state.request_id,
            status.name.lower() if status else "http_error",
            status.phrase if status else "Request failed.",
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        fields = {
            # The first location item is a fixed request scope (body, query, etc.).
            str(error["loc"][0]): "Invalid request input."
            for error in exc.errors()
            if error["loc"]
        }
        return problem(
            422,
            request.state.request_id,
            "validation_error",
            "The request is invalid.",
            fields=fields,
        )


class RequestMetadata:
    """Apply correlation and logging without buffering streaming responses."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        start = perf_counter()
        request_id = uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id
        status = 500
        started = False

        # Cap small JSON requests before
        # Pydantic/JSON parsing, including requests sent without Content-Length.
        path = scope["path"]
        bounded = scope["method"] in ("POST", "PATCH") and (
            path == "/api/v1/conversations"
            or path.startswith("/api/v1/conversations/")
            or path.startswith("/api/v1/ai/runs/")
            or path == "/api/v1/ai/context"
            or path.startswith("/api/v1/auth/")
            or path.startswith("/api/v1/admin/")
            or path == "/api/v1/feedback"
        )
        body_bytes = 0

        async def bounded_receive() -> Message:
            nonlocal body_bytes
            message = await receive()
            if message["type"] == "http.request":
                body_bytes += len(message.get("body", b""))
                if body_bytes > 32_768:
                    raise HTTPException(413, "Request body is too large.")
            return message

        async def send_with_metadata(message: Message) -> None:
            nonlocal status, started
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["x-request-id"] = request_id
                headers["cache-control"] = "no-store"
                headers["x-content-type-options"] = "nosniff"
                started = True
            await send(message)

        try:
            await self.app(
                scope, bounded_receive if bounded else receive, send_with_metadata
            )
        except Exception:
            logger.error(
                "event=request_failed request_id=%s code=internal_error", request_id
            )
            if started:
                # Terminate a partial response with a safe error for the server log.
                raise RuntimeError("Response interrupted") from None
            response = problem(
                500, request_id, "internal_error", "An internal error occurred."
            )
            await response(scope, receive, send_with_metadata)
        finally:
            logger.info(
                "event=request_completed request_id=%s status=%d duration_ms=%.1f",
                request_id,
                status,
                (perf_counter() - start) * 1000,
            )
