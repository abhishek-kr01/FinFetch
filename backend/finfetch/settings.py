from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError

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
    research_fixtures: bool = False
    sec_fundamentals_pilot: bool = False
    news_pilot: bool = False
    disclosures_pilot: bool = False
    alert_fixtures: bool = False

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
                return
        except ValueError:
            pass
        raise ValueError("An HTTP(S) app origin is required (HTTPS outside local/test)")

    @classmethod
    def load(cls) -> Self:
        # BaseSettings reads the validated fields from the process and dedicated V2 dotenv file.
        return cls()  # type: ignore[call-arg]
