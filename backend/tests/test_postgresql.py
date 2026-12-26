import os

import pytest
from fastapi.testclient import TestClient

from finfetch.main import create_app


@pytest.mark.integration
def test_readiness_on_migrated_postgresql() -> None:
    if not os.getenv("FINFETCH_DATABASE_URL"):
        pytest.skip("requires an isolated PostgreSQL database in FINFETCH_DATABASE_URL")
    with TestClient(create_app()) as client:
        ready = client.get("/api/v1/health/ready")
        assert ready.status_code == 200 and ready.json() == {"status": "ready"}
