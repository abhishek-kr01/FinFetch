import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from pydantic import SecretStr, ValidationError

from finfetch.main import create_app
from finfetch.settings import Settings

ORIGIN = "http://127.0.0.1:3100"
PASSWORD = "a long test-only phrase"
REPLACEMENT = "a different test phrase"


def address() -> str:
    return f"{uuid4().hex}@example.test"


@pytest.fixture
def browser() -> Iterator[TestClient]:
    if os.getenv("FINFETCH_APP_ENV") != "test" or not os.getenv(
        "FINFETCH_DATABASE_URL"
    ):
        pytest.skip("requires the isolated test PostgreSQL database")
    settings = Settings(app_env="test", app_origin=ORIGIN, auth_fixtures=True)  # type: ignore[call-arg]
    with TestClient(
        create_app(settings), base_url=ORIGIN, client=("127.0.0.1", 50000)
    ) as client:
        yield client


def csrf(client: TestClient) -> dict[str, str]:
    result = client.get("/api/v1/auth/context")
    assert result.status_code == 200
    assert result.headers["cache-control"] == "no-store"
    assert result.json()["fixtures"]
    return {"Origin": ORIGIN, "X-FinFetch-CSRF": result.json()["csrf"]}


def send(
    client: TestClient, path: str, body: object | None = None, method: str = "POST"
) -> Response:
    return cast(
        Response,
        client.request(method, "/api/v1" + path, json=body, headers=csrf(client)),
    )


def register(client: TestClient, email: str) -> Response:
    return send(
        client,
        "/auth/register",
        {"email": email, "name": "Fixture Researcher", "password": PASSWORD},
    )


def login(client: TestClient, email: str, password: str = PASSWORD) -> Response:
    return send(client, "/auth/login", {"email": email, "password": password})


def mail_token(client: TestClient, purpose: str) -> str:
    response = send(client, f"/auth/fixture/message?purpose={purpose}")
    assert response.status_code == 200
    return str(response.json()["link"]).partition("#token=")[2]


def verified_account(client: TestClient, email: str) -> None:
    assert register(client, email).status_code == 202
    assert (
        send(
            client, "/auth/verify", {"token": mail_token(client, "verify")}
        ).status_code
        == 200
    )
    assert login(client, email).status_code == 200


def google(
    client: TestClient, email: str, intent: str = "sign-in", password: str | None = None
) -> Response:
    start = send(client, "/auth/google/start", {"intent": intent, "password": password})
    assert start.status_code == 200
    state = start.json()["state"]
    grant = send(
        client, "/auth/google/fixture/authorize", {"state": state, "email": email}
    )
    assert grant.status_code == 200
    return send(
        client, "/auth/google/callback", {"state": state, "code": grant.json()["code"]}
    )


def test_fixture_configuration_rejects_a_hosted_origin() -> None:
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            app_origin="https://example.test",
            database_url=SecretStr("postgresql+asyncpg://localhost/scratch"),
            auth_fixtures=True,
        )


def test_openapi_describes_account_success_and_problem_contracts() -> None:
    app = create_app(
        Settings(
            app_env="test",
            database_url=SecretStr("postgresql+asyncpg://localhost/scratch"),
        )
    )
    paths = app.openapi()["paths"]
    expected = {
        ("/auth/context", "get", "200"): "BrowserContext",
        ("/auth/login", "post", "200"): "Profile",
        ("/auth/register", "post", "202"): "CheckEmail",
        ("/auth/verify", "post", "200"): "VerificationResult",
        ("/auth/google/callback", "post", "200"): "OAuthResult",
        ("/me", "delete", "202"): "DeletionResult",
        ("/me", "delete", "403"): "Problem",
        ("/auth/login", "post", "429"): "Problem",
    }
    for (path, method, status), name in expected.items():
        response = paths["/api/v1" + path][method]["responses"][status]
        assert (
            response["content"]["application/json"]["schema"]["$ref"]
            == f"#/components/schemas/{name}"
        )


def test_fixture_routes_default_to_disabled() -> None:
    settings = Settings(
        app_env="test",
        database_url=SecretStr("postgresql+asyncpg://localhost/scratch"),
        auth_fixtures=False,
    )
    with TestClient(create_app(settings), client=("127.0.0.1", 50000)) as client:
        assert client.get("/api/v1/auth/context").json() == {
            "fixtures": False,
            "email_auth": False,
            "google_oauth": False,
            "csrf": "",
            "account": None,
            "session_scope": None,
        }
        assert (
            client.post("/api/v1/auth/fixture/message?purpose=verify").status_code
            == 503
        )


def test_fixture_rejects_non_loopback_requests() -> None:
    settings = Settings(
        app_env="test",
        database_url=SecretStr("postgresql+asyncpg://localhost/scratch"),
        auth_fixtures=True,
    )
    with TestClient(create_app(settings), client=("192.0.2.20", 50000)) as client:
        assert not client.get("/api/v1/auth/context").json()["fixtures"]
        assert (
            client.post("/api/v1/auth/fixture/message?purpose=verify").status_code
            == 503
        )


def test_browser_cookie_is_host_only_and_secure_on_https() -> None:
    origin = "https://127.0.0.1:3100"
    settings = Settings(
        app_env="test",
        app_origin=origin,
        auth_fixtures=True,
        database_url=SecretStr("postgresql+asyncpg://localhost/scratch"),
    )
    with TestClient(
        create_app(settings), base_url=origin, client=("127.0.0.1", 50000)
    ) as client:
        cookie = client.get("/api/v1/auth/context").headers["set-cookie"]
        assert cookie.startswith("__Host-finfetch_browser=")
        assert "HttpOnly" in cookie and "Secure" in cookie and "SameSite=lax" in cookie
        assert "Path=/" in cookie and "Domain=" not in cookie


@pytest.mark.integration
def test_password_change_rotates_and_revokes_owned_sessions(
    browser: TestClient,
) -> None:
    email = address()
    verified_account(browser, email)
    other_cookie = browser.cookies.get("finfetch_session")
    browser.cookies.delete("finfetch_session")
    assert login(browser, email).status_code == 200
    current_cookie = browser.cookies.get("finfetch_session")
    records = browser.get("/api/v1/me/sessions").json()
    other = next(item for item in records if not item["current"])
    assert (
        send(browser, f"/me/sessions/{other['id']}", method="DELETE").status_code == 204
    )
    assert len(browser.get("/api/v1/me/sessions").json()) == 1
    body = {"current_password": PASSWORD, "password": REPLACEMENT}
    assert send(browser, "/me/password", body).status_code == 204
    assert browser.cookies.get("finfetch_session") != current_cookie
    assert browser.get("/api/v1/me").status_code == 200
    for old in (current_cookie, other_cookie):
        assert (
            browser.get(
                "/api/v1/me", headers={"Cookie": f"finfetch_session={old}"}
            ).status_code
            == 401
        )
    assert login(browser, email).status_code == 401
    assert login(browser, email, REPLACEMENT).status_code == 200


@pytest.mark.integration
def test_expired_tokens_and_idle_sessions(
    browser: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    email = address()
    verified_account(browser, email)
    assert send(browser, "/auth/forgot", {"email": email}).status_code == 202
    reset_token = mail_token(browser, "reset")
    ahead = datetime.now(UTC) + timedelta(days=8)
    monkeypatch.setattr("finfetch.identity.service.now", lambda: ahead)
    assert browser.get("/api/v1/me").status_code == 401
    assert (
        send(
            browser, "/auth/reset", {"token": reset_token, "password": REPLACEMENT}
        ).status_code
        == 400
    )


@pytest.mark.integration
def test_registration_verification_preferences_and_recovery(
    browser: TestClient,
) -> None:
    email = address()
    good = register(browser, email.upper())
    duplicate = register(browser, email)
    assert good.status_code == duplicate.status_code == 202
    assert good.json() == duplicate.json() == {"status": "check_email"}
    pending = login(browser, email)
    assert pending.status_code == 200 and not pending.json()["verified"]
    assert "HttpOnly" in pending.headers["set-cookie"]
    assert "SameSite=lax" in pending.headers["set-cookie"]
    assert browser.get("/api/v1/me").status_code == 403
    verify_token = mail_token(browser, "verify")
    assert (
        send(
            browser, "/auth/reset", {"token": verify_token, "password": REPLACEMENT}
        ).status_code
        == 400
    )
    old_cookie = browser.cookies.get("finfetch_session")
    assert send(browser, "/auth/verify", {"token": verify_token}).json() == {
        "signed_in": True
    }
    assert browser.cookies.get("finfetch_session") != old_cookie
    assert send(browser, "/auth/verify", {"token": verify_token}).status_code == 400
    updated = send(
        browser,
        "/me",
        {"name": "Updated researcher", "theme": "dark", "email_alerts": True},
        "PATCH",
    )
    assert updated.json()["name"] == "Updated researcher"
    assert updated.json()["theme"] == "dark"
    assert send(browser, "/me/welcome").status_code == 204
    assert not browser.get("/api/v1/me").json()["welcome_pending"]
    first = send(browser, "/auth/forgot", {"email": email})
    second = send(browser, "/auth/forgot", {"email": address()})
    assert first.json() == second.json() == {"status": "check_email"}
    reset_token = mail_token(browser, "reset")
    assert (
        send(
            browser, "/auth/reset", {"token": reset_token, "password": REPLACEMENT}
        ).status_code
        == 204
    )
    assert browser.get("/api/v1/me").status_code == 401
    assert (
        send(
            browser, "/auth/reset", {"token": reset_token, "password": PASSWORD}
        ).status_code
        == 400
    )
    assert login(browser, email).status_code == 401
    assert login(browser, email, REPLACEMENT).status_code == 200
    assert send(browser, "/auth/logout-all").status_code == 204
    assert browser.get("/api/v1/me").status_code == 401


@pytest.mark.integration
def test_csrf_throttling_ownership_and_confirmed_deletion(browser: TestClient) -> None:
    email = address()
    body = {"email": email, "name": "Fixture", "password": PASSWORD}
    assert browser.post("/api/v1/auth/register", json=body).status_code == 403
    headers = csrf(browser)
    assert (
        browser.post(
            "/api/v1/auth/register",
            json=body,
            headers={**headers, "Origin": "https://other.example.test"},
        ).status_code
        == 403
    )
    assert register(browser, email).status_code == 202
    assert register(browser, email).status_code == 202
    assert register(browser, email).status_code == 202
    blocked = register(browser, email)
    assert blocked.status_code == 429 and blocked.headers["Retry-After"]
    assert (
        send(
            browser, "/auth/verify", {"token": mail_token(browser, "verify")}
        ).status_code
        == 200
    )
    assert login(browser, email).status_code == 200
    original_cookie = browser.cookies.get("finfetch_session")
    session_id = browser.get("/api/v1/me/sessions").json()[0]["id"]
    assert browser.get("/api/v1/me/sessions").json()[0]["current"]
    browser.cookies.delete("finfetch_session")
    other = address()
    verified_account(browser, other)
    assert (
        send(browser, f"/me/sessions/{session_id}", method="DELETE").status_code == 404
    )
    assert (
        send(
            browser, "/me", {"confirm": True, "password": "wrong password"}, "DELETE"
        ).status_code
        == 403
    )
    assert (
        send(
            browser, "/me", {"confirm": False, "password": PASSWORD}, "DELETE"
        ).status_code
        == 422
    )
    deleted = send(browser, "/me", {"confirm": True, "password": PASSWORD}, "DELETE")
    assert deleted.status_code == 202 and deleted.json() == {
        "status": "cleanup_pending"
    }
    assert browser.get("/api/v1/me").status_code == 401
    assert login(browser, other).status_code == 401
    assert original_cookie
    assert (
        browser.get(
            "/api/v1/me", headers={"Cookie": f"finfetch_session={original_cookie}"}
        ).json()["email"]
        == email
    )


@pytest.mark.integration
def test_fixture_callback_binding_linking_and_google_reauthentication(
    browser: TestClient,
) -> None:
    first = address()
    verified_account(browser, first)
    assert send(browser, "/auth/logout").status_code == 204
    assert google(browser, first).json()["code"] == "oauth_collision"
    assert login(browser, first).status_code == 200
    assert (
        send(
            browser, "/auth/google/start", {"intent": "link", "password": "wrong"}
        ).status_code
        == 403
    )
    assert google(browser, first, "link", PASSWORD).json() == {"status": "linked"}
    assert send(browser, "/auth/logout").status_code == 204
    assert google(browser, first).json() == {"status": "signed_in"}
    assert browser.get("/api/v1/me").json()["google_linked"]
    assert send(browser, "/auth/logout").status_code == 204

    state = send(browser, "/auth/google/start", {}).json()["state"]
    fixture_cookie = browser.cookies.get("finfetch_browser")
    assert fixture_cookie
    browser.cookies.delete("finfetch_browser")
    second = address()
    assert (
        send(
            browser, "/auth/google/fixture/authorize", {"state": state, "email": second}
        ).status_code
        == 400
    )
    browser.cookies.clear()
    browser.cookies.set(
        "finfetch_browser", fixture_cookie, domain="127.0.0.1", path="/"
    )
    code = send(
        browser, "/auth/google/fixture/authorize", {"state": state, "email": second}
    ).json()["code"]
    assert (
        send(
            browser, "/auth/google/callback", {"state": state, "code": code}
        ).status_code
        == 200
    )
    assert (
        send(
            browser, "/auth/google/callback", {"state": state, "code": code}
        ).status_code
        == 400
    )
    assert not browser.get("/api/v1/me").json()["has_password"]
    assert send(browser, "/me", {"confirm": True}, "DELETE").status_code == 403
    assert google(browser, first, "delete").status_code == 403
    assert google(browser, second, "delete").json() == {"status": "delete_confirm"}
    assert send(browser, "/me", {"confirm": True}, "DELETE").status_code == 202
