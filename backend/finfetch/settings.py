from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError

from finfetch.identity.contracts import Email

BACKEND_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="FINFETCH_",
        env_file=BACKEND_ROOT / ".env.v2",
        extra="ignore",
        hide_input_in_errors=True,
        frozen=True,
    )

    app_env: Literal["local", "test", "staging", "production"] = "local"
    app_origin: str = "http://127.0.0.1:3000"
    database_url: SecretStr
    log_level: Literal["INFO", "WARNING", "ERROR"] = "INFO"
    auth_fixtures: bool = False
    auth_email_enabled: bool = False
    resend_api_key: SecretStr | None = None
    email_from: Email | None = None
    auth_rate_key: SecretStr | None = None
    auth_email_test_recipient: Email | None = None
    auth_email_daily_limit: int = Field(default=25, ge=1, le=90)
    google_oauth_enabled: bool = False
    google_client_id: str = ""
    google_client_secret: SecretStr | None = None
    google_redirect_uri: str = ""
    google_test_email: Email | None = None
    admin_fixtures: bool = False
    research_fixtures: bool = False
    sec_fundamentals_pilot: bool = False
    news_pilot: bool = False
    disclosures_pilot: bool = False
    alert_fixtures: bool = False
    ai_fixtures: bool = False
    attachment_fixtures: bool = False
    gemini_api_key: SecretStr | None = None
    gemini_model: Literal["gemini-3.1-flash-lite"] = "gemini-3.1-flash-lite"
    gemini_probe_enabled: bool = False
    gemini_verified_rpm: int = Field(default=0, ge=0)
    gemini_verified_tpm: int = Field(default=0, ge=0)
    gemini_verified_rpd: int = Field(default=0, ge=0)

    @property
    def database(self) -> URL:
        return make_url(self.database_url.get_secret_value())

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: SecretStr) -> SecretStr:
        try:
            url = make_url(value.get_secret_value())
            if url.drivername == "postgresql+asyncpg" and url.host and url.database:
                return value
        except (ArgumentError, ValueError):
            pass
        raise ValueError(
            "A PostgreSQL (postgresql+asyncpg) URL with a host and database is required"
        )

    @field_validator(
        "email_from", "auth_email_test_recipient", "google_test_email", mode="before"
    )
    @classmethod
    def blank_email_is_unset(cls, value: object) -> object:
        return None if value == "" else value

    def model_post_init(self, __context: object, /) -> None:
        try:
            origin = urlsplit(self.app_origin)
            port = origin.port
            if (
                origin.hostname
                and origin.scheme in ("http", "https")
                and (port is None or port > 0)
                and origin.username is None
                and origin.password is None
                and not (origin.query or origin.fragment)
                and origin.path in ("", "/")
                and self.app_origin.rstrip("/") == f"{origin.scheme}://{origin.netloc}"
                and (self.app_env in ("local", "test") or origin.scheme == "https")
            ):
                if self.auth_fixtures and (
                    self.app_env not in ("local", "test")
                    or origin.hostname not in ("localhost", "127.0.0.1", "::1")
                ):
                    raise ValueError(
                        "Account fixtures require local/test and a loopback app origin"
                    )
                if self.attachment_fixtures and not self.ai_fixtures:
                    raise ValueError("Attachment fixtures require local AI fixtures.")
                if (
                    self.ai_fixtures
                    or self.attachment_fixtures
                    or self.gemini_probe_enabled
                ):
                    if (
                        not self.auth_fixtures
                        or self.app_env not in ("local", "test")
                        or origin.hostname not in ("localhost", "127.0.0.1", "::1")
                        or self.database.host not in ("localhost", "127.0.0.1", "::1")
                    ):
                        raise ValueError(
                            "AI experiments require isolated local settings."
                        )
                if self.gemini_probe_enabled and (
                    not self.gemini_api_key
                    or not self.gemini_api_key.get_secret_value().strip()
                    or min(
                        self.gemini_verified_rpm,
                        self.gemini_verified_tpm,
                        self.gemini_verified_rpd,
                    )
                    < 1
                ):
                    raise ValueError(
                        "Gemini experiments require verified free project limits and a key."
                    )
                return
        except ValueError:
            pass
        raise ValueError("An HTTP(S) app origin is required (HTTPS outside local/test)")

    @model_validator(mode="after")
    def validate_account_providers(self) -> Self:
        if not (self.auth_email_enabled or self.google_oauth_enabled):
            return self
        origin = urlsplit(self.app_origin)
        if (
            self.auth_fixtures
            or not self.auth_rate_key
            or len(self.auth_rate_key.get_secret_value().strip()) < 32
            or (
                origin.scheme != "https"
                and origin.hostname not in ("localhost", "127.0.0.1", "::1")
            )
        ):
            raise ValueError("Live account providers require safe isolated settings")
        if self.auth_email_enabled and (
            not self.resend_api_key
            or not self.resend_api_key.get_secret_value().strip()
            or not self.email_from
            or (self.app_env != "production" and not self.auth_email_test_recipient)
        ):
            raise ValueError(
                "Account email requires a sender, key and safe test settings"
            )
        if self.google_oauth_enabled and (
            not self.google_client_id.endswith(".apps.googleusercontent.com")
            or not self.google_client_secret
            or not self.google_client_secret.get_secret_value().strip()
            or (self.app_env != "production" and not self.google_test_email)
            or self.google_redirect_uri
            != f"{self.app_origin.rstrip('/')}/api/v1/auth/google/callback"
        ):
            raise ValueError(
                "Google OAuth requires credentials and the same-origin callback"
            )
        return self

    @classmethod
    def load(cls) -> Self:
        # BaseSettings reads the validated fields from the process and dedicated V2 dotenv file.
        return cls()  # type: ignore[call-arg]
