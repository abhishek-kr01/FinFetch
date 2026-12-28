import asyncio
import logging
import ssl
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine

from finfetch.db import database_connect_args
from finfetch.main import create_app
from finfetch.settings import Settings


def local_settings() -> Settings:
    return Settings(
        app_env="test",
        app_origin="http://127.0.0.1:3100",
        database_url=SecretStr(
            "postgresql+asyncpg://example@127.0.0.1:1/finfetch_unit"
        ),
        log_level="INFO",
    )


def test_settings_reject_non_postgresql_and_redact() -> None:
    with pytest.raises(ValidationError) as invalid:
        Settings(
            database_url=SecretStr("mongodb://credential-probe@example.test/data"),
        )
    assert "credential-probe" not in str(invalid.value)
    assert "postgresql+asyncpg" in str(invalid.value)


def test_production_origin_requires_https() -> None:
    with pytest.raises(ValidationError, match="HTTPS"):
        Settings(
            app_env="production",
            app_origin="http://example.test",
            database_url=local_settings().database_url,
        )


def test_liveness_and_capabilities_do_not_need_database() -> None:
    with TestClient(create_app(local_settings())) as client:
        live = client.get("/api/v1/health/live")
        assert live.status_code == 200 and live.json() == {"status": "ok"}
        assert live.headers["x-request-id"]
        assert live.headers["cache-control"] == "no-store"
        assert client.get("/health/live").json() == {"status": "ok"}
        assert client.get("/api/v1/capabilities").json() == {
            "data_mode": "synthetic",
            "markets": {"US": False, "IN": False},
            "ai": False,
            "native_grounding": False,
            "private_document_ai": False,
        }
        schema = client.get("/openapi.json").json()
        assert "/api/v1/health/ready" in schema["paths"]
        assert "503" in schema["paths"]["/api/v1/health/ready"]["get"]["responses"]


def test_readiness_is_bounded_and_redacted_when_database_is_down() -> None:
    with TestClient(
        create_app(local_settings()), base_url="http://127.0.0.1"
    ) as client:
        response = client.get("/health/ready")
        assert response.status_code == 503
        assert response.json() == {
            "code": "not_ready",
            "message": "The service is not ready.",
            "request_id": response.headers["x-request-id"],
        }


def test_verify_full_uses_trusted_ca_and_hostname_validation() -> None:
    url = make_url("postgresql+asyncpg://example.test/finfetch?ssl=verify-full")
    context = database_connect_args(url)["ssl"]
    assert isinstance(context, ssl.SSLContext)
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
    assert "ssl" not in database_connect_args(local_settings().database)


@pytest.mark.parametrize(
    ("outcomes", "status"),
    [
        (("timeout", "current"), 200),
        (("timeout", "timeout"), 503),
        (("stale",), 503),
    ],
)
def test_readiness_retries_connections_and_requires_current_schema(
    monkeypatch: pytest.MonkeyPatch, outcomes: tuple[str, ...], status: int
) -> None:
    app = create_app(local_settings())
    results = iter(outcomes)

    @asynccontextmanager
    async def connect(engine: AsyncEngine) -> AsyncIterator[AsyncMock]:
        assert engine is app.state.database.engine
        match next(results):
            case "timeout":
                await asyncio.Event().wait()
            case "current":
                yield AsyncMock(
                    run_sync=AsyncMock(return_value=app.state.database.expected_heads)
                )
            case _:
                yield AsyncMock(run_sync=AsyncMock(return_value=set()))

    monkeypatch.setattr("finfetch.db.READINESS_ATTEMPT_TIMEOUT", 0.05)
    monkeypatch.setattr(AsyncEngine, "connect", connect)
    with TestClient(app) as client:
        assert client.get("/api/v1/health/ready").status_code == status
    assert next(results, None) is None


def test_error_contract_omits_request_input_and_server_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    app = create_app(local_settings())
    caplog.set_level(logging.INFO, logger="finfetch.http")

    @app.get("/test-validate")
    async def sample_validate(count: int) -> dict[str, int]:
        return {"count": count}

    @app.get("/test-failure")
    async def sample_failure() -> None:
        raise ValueError("test-sensitive-diagnostic")

    with TestClient(app) as client:
        missing = client.get("/not-found")
        invalid = client.get("/test-validate?count=test-sensitive-input")
        failure = client.get("/test-failure")
    assert missing.status_code == 404 and missing.json()["code"] == "not_found"
    assert invalid.status_code == 422 and set(invalid.json()["field_errors"]) == {
        "query"
    }
    assert failure.status_code == 500 and failure.json()["code"] == "internal_error"
    for response in (missing, invalid, failure):
        assert response.json()["request_id"] == response.headers["x-request-id"]
        assert "test-sensitive" not in response.text
    assert "test-sensitive" not in caplog.text
    assert "event=request_failed" in caplog.text
