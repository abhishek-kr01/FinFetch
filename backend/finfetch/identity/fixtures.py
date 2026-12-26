"""Loopback-only, in-memory simulations. The browser never supplies trusted claims."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from finfetch.identity.contracts import Intent, Purpose
from finfetch.identity.security import digest, now, token


@dataclass
class OAuthFlow:
    browser: str
    expires: datetime
    intent: Intent
    session_id: UUID | None
    verifier: str
    nonce: str
    code_hash: str | None = None
    claims: FixtureClaims | None = None


@dataclass(frozen=True)
class FixtureClaims:
    email: str
    subject: str
    nonce: str
    challenge: str


class Fixtures:
    def __init__(self) -> None:
        self.mail: dict[tuple[str, Purpose], tuple[datetime, str]] = {}
        self.flows: dict[str, OAuthFlow] = {}

    def deliver(
        self, browser: str, purpose: Purpose, raw: str, expires: datetime
    ) -> None:
        self.mail = {key: item for key, item in self.mail.items() if item[0] > now()}
        self.mail[(digest(browser), purpose)] = (expires, raw)
        if len(self.mail) > 128:
            self.mail.pop(next(iter(self.mail)))

    def link(self, browser: str, purpose: Purpose) -> str | None:
        item = self.mail.get((digest(browser), purpose))
        if item is None or item[0] <= now():
            return None
        path = "verify" if purpose == "verify" else "reset"
        return f"/account/{path}#token={item[1]}"

    def start(self, browser: str, intent: Intent, session_id: UUID | None) -> str:
        self.flows = {
            key: flow for key, flow in self.flows.items() if flow.expires > now()
        }
        state = token()
        self.flows[digest(state)] = OAuthFlow(
            digest(browser),
            now() + timedelta(minutes=5),
            intent,
            session_id,
            token(),
            token(),
        )
        if len(self.flows) > 128:
            self.flows.pop(next(iter(self.flows)))
        return state

    def get(self, browser: str, state: str) -> OAuthFlow | None:
        flow = self.flows.get(digest(state))
        return (
            flow
            if flow and flow.browser == digest(browser) and flow.expires > now()
            else None
        )

    def authorize(self, browser: str, state: str, email: str) -> str | None:
        flow = self.get(browser, state)
        if not flow or flow.code_hash:
            return None
        code = token()
        flow.code_hash = digest(code)
        flow.claims = FixtureClaims(
            email, digest(email), flow.nonce, digest(flow.verifier)
        )
        return code

    def consume(
        self, browser: str, state: str, code: str
    ) -> tuple[OAuthFlow, FixtureClaims] | None:
        flow = self.get(browser, state)
        if not flow or not flow.claims or flow.code_hash != digest(code):
            return None
        self.flows.pop(digest(state))
        if flow.claims.nonce != flow.nonce or flow.claims.challenge != digest(
            flow.verifier
        ):
            return None
        return flow, flow.claims

    def cancel(self, browser: str, state: str) -> None:
        if self.get(browser, state):
            self.flows.pop(digest(state))
