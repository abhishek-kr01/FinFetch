"""Google OIDC code exchange for the same-origin account routes."""

import asyncio
from base64 import urlsafe_b64encode
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import partial
from hashlib import sha256
from json import dumps
from typing import Annotated
from urllib.parse import urlencode
from uuid import UUID

import httpx
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token
from pydantic import (
    BaseModel,
    StrictBool,
    StrictInt,
    StringConstraints,
    TypeAdapter,
    ValidationError,
)

from finfetch.identity.contracts import Email, Intent
from finfetch.identity.security import digest, now, token

GOOGLE_AUTHORIZE = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_ORIGIN = "https://oauth2.googleapis.com"
FLOW_LIFETIME = timedelta(minutes=5)


@dataclass(frozen=True)
class PendingGoogle:
    browser: str
    expires: datetime
    intent: Intent
    session_id: UUID | None
    next_path: str
    verifier: str
    nonce: str


class GoogleClaims(BaseModel):
    email: Email
    sub: Annotated[str, StringConstraints(pattern=r"^[!-~]{1,255}$")]
    nonce: str
    email_verified: StrictBool
    azp: str | None = None
    auth_time: StrictInt | None = None
    hd: str | None = None

    @property
    def authoritative_email(self) -> bool:
        return self.email.endswith("@gmail.com") or bool(self.hd)


class GoogleOAuth:
    def __init__(self, client_id: str, secret: str, redirect_uri: str) -> None:
        self.client_id = client_id
        self.secret = secret
        self.redirect_uri = redirect_uri
        self.pending: dict[str, PendingGoogle] = {}
        self.client = httpx.AsyncClient(
            base_url=GOOGLE_TOKEN_ORIGIN, timeout=4.0, follow_redirects=False
        )

    async def close(self) -> None:
        await self.client.aclose()

    def start(
        self, browser: str, intent: Intent, session_id: UUID | None, next_path: str
    ) -> tuple[str, str]:
        at = now()
        self.pending = {
            key: flow for key, flow in self.pending.items() if flow.expires > at
        }
        state = token()
        flow = PendingGoogle(
            digest(browser),
            at + FLOW_LIFETIME,
            intent,
            session_id,
            next_path,
            token(),
            token(),
        )
        self.pending[digest(state)] = flow
        if len(self.pending) > 128:
            self.pending.pop(next(iter(self.pending)))
        challenge = (
            urlsafe_b64encode(sha256(flow.verifier.encode()).digest())
            .decode()
            .rstrip("=")
        )
        params = {
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "nonce": flow.nonce,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "prompt": "select_account",
        }
        if intent == "delete":
            params["claims"] = dumps({"id_token": {"auth_time": {"essential": True}}})
        return state, f"{GOOGLE_AUTHORIZE}?{urlencode(params)}"

    def consume(self, browser: str, state: str) -> PendingGoogle | None:
        state_key = digest(state)
        flow = self.pending.get(state_key)
        if flow and flow.expires > now() and flow.browser == digest(browser):
            return self.pending.pop(state_key)
        return None

    def verify_id_token(self, encoded: str) -> GoogleClaims:
        # Use Google's verifier for signature, issuer, audience and expiry checks.
        trusted = id_token.verify_oauth2_token(  # type: ignore[no-untyped-call]
            encoded, partial(GoogleRequest(), timeout=4.0), self.client_id
        )
        return GoogleClaims.model_validate(trusted)

    async def exchange(self, flow: PendingGoogle, code: str) -> GoogleClaims | None:
        try:
            async with asyncio.timeout(8):
                response = await self.client.post(
                    "/token",
                    data={
                        "grant_type": "authorization_code",
                        "code": code,
                        "client_id": self.client_id,
                        "client_secret": self.secret,
                        "redirect_uri": self.redirect_uri,
                        "code_verifier": flow.verifier,
                    },
                )
                response.raise_for_status()
                encoded = (
                    TypeAdapter(dict[str, object])
                    .validate_json(response.content)
                    .get("id_token")
                )
                if not isinstance(encoded, str) or len(encoded) > 16_384:
                    return None
                claims = await asyncio.to_thread(self.verify_id_token, encoded)
        except (
            httpx.HTTPError,
            GoogleAuthError,
            TimeoutError,
            ValidationError,
            ValueError,
        ):
            return None
        if not claims.email_verified or claims.nonce != flow.nonce:
            return None
        if flow.intent == "delete" and (
            claims.auth_time is None
            or not (flow.expires - FLOW_LIFETIME - timedelta(seconds=30)).timestamp()
            <= claims.auth_time
            <= (now() + timedelta(seconds=30)).timestamp()
        ):
            return None
        return claims if claims.azp in (None, self.client_id) else None
