import logging

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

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
