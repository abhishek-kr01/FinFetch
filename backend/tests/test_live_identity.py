import json
import os
import re
from base64 import urlsafe_b64encode
from hashlib import sha256
from typing import cast
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from finfetch.identity.google import GoogleClaims, GoogleOAuth
from finfetch.main import create_app
from finfetch.settings import Settings

ORIGIN = "https://finfetch.example.test"
PASSWORD = "a long test-only phrase"
UPDATED = "a different test-only phrase"


def isolated_url() -> SecretStr:
    value = os.getenv("FINFETCH_DATABASE_URL")
    if os.getenv("FINFETCH_APP_ENV") != "test" or not value:
        pytest.skip("requires the isolated test PostgreSQL database")
    return SecretStr(value)


def send(client: TestClient, route: str, body: object) -> httpx.Response:
    context = client.get("/api/v1/auth/context").json()
    assert context["csrf"] and not context["fixtures"]
    return cast(
        httpx.Response,
        client.request(
            "POST",
            f"/api/v1{route}",
            json=body,
            headers={"Origin": ORIGIN, "X-FinFetch-CSRF": context["csrf"]},
        ),
    )


@pytest.mark.integration
def test_resend_post_commit_links_and_quota() -> None:
    recipient = f"{uuid4().hex}@finfetch-mail.test"
    messages: list[dict[str, str | list[str]]] = []

    def provider(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://api.resend.com/emails"
        assert request.headers["Idempotency-Key"].startswith("account-")
        messages.append(json.loads(request.content))
        return httpx.Response(200 if len(messages) < 3 else 429)

    config = Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="test",
        app_origin=ORIGIN,
        database_url=isolated_url(),
        auth_email_enabled=True,
        email_from="research@finfetch-mail.test",
        resend_api_key=SecretStr("test credential"),
        auth_rate_key=SecretStr(uuid4().hex),
        auth_email_test_recipient=recipient,
        auth_email_daily_limit=3,
    )

    def message_token(index: int, purpose: str) -> str:
        message = messages[index]
        assert message["to"] == [recipient]
        link = re.search(r"https://[^\s]+", str(message["text"]))
        assert link
        parsed = urlsplit(link.group())
        assert f"{parsed.scheme}://{parsed.netloc}" == ORIGIN
        assert parsed.path == f"/account/{purpose}" and not parsed.query
        return parsed.fragment.removeprefix("token=")

    app = create_app(config)
    with TestClient(app, base_url=ORIGIN) as client:
        assert client.portal
        client.portal.call(app.state.account_mailer.client.aclose)
        app.state.account_mailer.client = httpx.AsyncClient(
            base_url="https://api.resend.com", transport=httpx.MockTransport(provider)
        )
        body = {"email": recipient, "password": PASSWORD, "name": "Test Researcher"}
        assert client.post("/api/v1/auth/register", json=body).status_code == 403
        assert (
            send(
                client, "/auth/register", {**body, "email": "other@example.test"}
            ).status_code
            == 422
        )
        assert send(client, "/auth/register", body).json() == {"status": "check_email"}
        assert send(client, "/auth/register", body).status_code == 202
        assert len(messages) == 1
        verification = {"token": message_token(0, "verify")}
        assert send(client, "/auth/verify", verification).status_code == 200
        assert send(client, "/auth/verify", verification).status_code == 400
        assert (
            send(
                client, "/auth/login", {"email": recipient, "password": PASSWORD}
            ).status_code
            == 200
        )
        assert (
            send(client, "/auth/fixture/message?purpose=verify", {}).status_code == 503
        )
        assert send(client, "/auth/forgot", {"email": recipient}).status_code == 202
        reset = {"token": message_token(1, "reset"), "password": UPDATED}
        assert send(client, "/auth/reset", reset).status_code == 204
        assert send(client, "/auth/reset", reset).status_code == 400
        assert (
            send(
                client, "/auth/login", {"email": recipient, "password": UPDATED}
            ).status_code
            == 200
        )
        assert send(client, "/auth/forgot", {"email": recipient}).json() == {
            "status": "check_email"
        }
        assert send(client, "/auth/forgot", {"email": recipient}).json() == {
            "status": "check_email"
        }
        assert len(messages) == 3


@pytest.mark.integration
def test_google_code_flow_consumes_state_and_uses_verified_subject(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = f"{uuid4().hex}@gmail.com"
    client_id = "finfetch-test.apps.googleusercontent.com"
    redirect = f"{ORIGIN}/api/v1/auth/google/callback"
    nonce = ""
    challenge = ""
    subject = uuid4().hex
    expected_email = email
    correct_nonce = True
    exchanges = 0

    def provider(request: httpx.Request) -> httpx.Response:
        nonlocal exchanges
        assert str(request.url) == "https://oauth2.googleapis.com/token"
        body = parse_qs(request.content.decode())
        assert body["client_id"] == [client_id] and body["redirect_uri"] == [redirect]
        verifier = body["code_verifier"][0]
        assert (
            urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
            == challenge
        )
        exchanges += 1
        return httpx.Response(200, json={"id_token": "synthetic-id-token"})

    def verify(_google: GoogleOAuth, raw: str) -> GoogleClaims:
        assert raw == "synthetic-id-token"
        return GoogleClaims(
            email=expected_email,
            sub=subject,
            nonce=nonce if correct_nonce else "unexpected",
            email_verified=True,
        )

    config = Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="test",
        app_origin=ORIGIN,
        database_url=isolated_url(),
        auth_rate_key=SecretStr(uuid4().hex),
        google_oauth_enabled=True,
        google_client_id=client_id,
        google_client_secret=SecretStr("test credential"),
        google_redirect_uri=redirect,
        google_test_email=email,
    )
    monkeypatch.setattr(GoogleOAuth, "verify_id_token", verify)
    app = create_app(config)
    with TestClient(app, base_url=ORIGIN) as client:
        assert client.portal
        client.portal.call(app.state.google_oauth.client.aclose)
        app.state.google_oauth.client = httpx.AsyncClient(
            base_url="https://oauth2.googleapis.com",
            transport=httpx.MockTransport(provider),
        )

        def begin(intent: str = "sign-in") -> str:
            nonlocal nonce, challenge
            response = send(
                client,
                "/auth/google/start",
                {"next_path": "/explore", "intent": intent},
            )
            assert response.status_code == 200
            parts = urlsplit(str(response.json()["authorization_url"]))
            values = parse_qs(parts.query)
            assert parts.netloc == "accounts.google.com"
            assert values["code_challenge_method"] == ["S256"]
            nonce, challenge = values["nonce"][0], values["code_challenge"][0]
            return (
                "/api/v1/auth/google/callback?state="
                + values["state"][0]
                + "&code=synthetic"
            )

        assert (
            send(
                client,
                "/auth/register",
                {"email": email, "password": PASSWORD, "name": "Test"},
            ).status_code
            == 503
        )
        callback = begin()
        assert (
            client.get(callback.replace("state=", "wrong="), follow_redirects=False)
            .headers["Location"]
            .endswith("google_failed")
        )
        assert exchanges == 0
        result = client.get(callback, follow_redirects=False)
        assert result.status_code == 303
        assert result.headers["Location"] == "/account/welcome?next=%2Fexplore"
        assert result.headers["Referrer-Policy"] == "no-referrer"
        assert client.get("/api/v1/me").json()["email"] == email
        assert (
            client.get(callback, follow_redirects=False)
            .headers["Location"]
            .endswith("google_failed")
        )
        assert exchanges == 1
        correct_nonce = False
        assert (
            client.get(begin(), follow_redirects=False)
            .headers["Location"]
            .endswith("google_failed")
        )
        correct_nonce = True
        assert (
            client.get(begin("delete"), follow_redirects=False).headers["Location"]
            == "/settings?notice=google_failed"
        )
        expected_email = "other@gmail.com"
        assert (
            client.get(begin(), follow_redirects=False)
            .headers["Location"]
            .endswith("google_failed")
        )
        expected_email = email
        subject = uuid4().hex
        assert (
            client.get(begin(), follow_redirects=False)
            .headers["Location"]
            .endswith("google_link_required")
        )
