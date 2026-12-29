from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

Email = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_lower=True,
        max_length=254,
        pattern=(
            r"(?i)^[a-z0-9][a-z0-9._+-]{0,63}@"
            r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
            r"(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$"
        ),
    ),
]
FixtureEmail = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_lower=True,
        max_length=254,
        pattern=r"(?i)^[a-z0-9][a-z0-9._+-]{0,63}@example\.test$",
    ),
]
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
Password = Annotated[str, StringConstraints(min_length=1, max_length=256)]
NewPassword = Annotated[str, StringConstraints(min_length=15, max_length=256)]
Opaque = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{43}$")]
Theme = Literal["light", "dark", "system"]
Purpose = Literal["verify", "reset"]
Intent = Literal["sign-in", "link", "delete"]


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class EmailInput(Payload):
    email: Email


class Login(EmailInput):
    password: Password


class Register(EmailInput):
    name: Name
    password: NewPassword


class Verify(Payload):
    token: Opaque


class Reset(Verify):
    password: NewPassword


class ChangePassword(Payload):
    current_password: Password
    password: NewPassword


class ProfileUpdate(Payload):
    name: Name
    theme: Theme
    email_alerts: bool


class DeleteAccount(Payload):
    confirm: Literal[True]
    password: Password | None = None


class OAuthStart(Payload):
    intent: Intent = "sign-in"
    password: Password | None = None
    next_path: Annotated[str, StringConstraints(max_length=1600)] = "/"


class OAuthAuthorize(Payload):
    state: Opaque
    email: FixtureEmail


class OAuthCancel(Payload):
    state: Opaque


class OAuthCallback(Payload):
    state: Opaque
    code: Opaque


class Profile(BaseModel):
    name: str
    email: str
    verified: bool
    has_password: bool
    google_linked: bool
    welcome_pending: bool
    theme: Theme
    email_alerts: bool


class BrowserContext(BaseModel):
    fixtures: bool
    email_auth: bool = False
    google_oauth: bool = False
    csrf: str
    account: Profile | None
    session_scope: UUID | None = None


class SessionInfo(BaseModel):
    id: UUID
    last_active: str
    current: bool


class CheckEmail(BaseModel):
    status: Literal["check_email"] = "check_email"


class VerificationResult(BaseModel):
    signed_in: bool


class FixtureMessage(BaseModel):
    link: str | None


class DeletionResult(BaseModel):
    status: Literal["cleanup_pending"] = "cleanup_pending"


class OAuthState(BaseModel):
    state: Opaque
    authorization_url: str | None = None


class OAuthCode(BaseModel):
    code: Opaque


class OAuthResult(BaseModel):
    status: Literal["signed_in", "linked", "delete_confirm"]
