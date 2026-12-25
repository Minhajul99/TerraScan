"""API settings, from the environment or the local .env file."""

from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

from terrascan.db.engine import parse_url

LOCAL_ORIGINS = ("http://localhost:5173", "http://127.0.0.1:5173")  # the Vite dev server


class ApiSettings(BaseSettings):
    # hide_input: a validation error must not print a value, it could be a password.
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", hide_input_in_errors=True, frozen=True
    )

    # Anything that is only allowed on a developer's machine checks for "local".
    env: Literal["local", "cloud"] = Field(default="cloud", validation_alias="ENV")
    # The API's own login, a member of terrascan_api. There is no fallback to the admin URL.
    database_url: SecretStr = Field(validation_alias="TERRASCAN_API_DATABASE_URL")
    database_host: str | None = Field(default=None, validation_alias="TERRASCAN_DATABASE_HOST")

    # Sign-in (spec §15.2). AUTH_DISABLED makes everyone the same local user.
    auth_disabled: bool = Field(default=False, validation_alias="AUTH_DISABLED")
    auth_issuer: str | None = Field(default=None, validation_alias="TERRASCAN_AUTH_ISSUER")
    auth_audience: str | None = Field(default=None, validation_alias="TERRASCAN_AUTH_AUDIENCE")
    auth_jwks_url: str | None = Field(default=None, validation_alias="TERRASCAN_AUTH_JWKS_URL")

    # The web app's address, as a JSON list. Local addresses are added in local.
    cors_origins: tuple[str, ...] = Field(default=(), validation_alias="TERRASCAN_CORS_ORIGINS")

    # The internal tile server. Without it the map layers answer 503.
    titiler_url: str | None = Field(default=None, validation_alias="TERRASCAN_TITILER_URL")

    # The internal Grad-CAM service. Without it explanations answer 503.
    explain_url: str | None = Field(default=None, validation_alias="TERRASCAN_EXPLAIN_URL")

    # Limits (spec §12).
    requests_per_minute: int = Field(default=60, validation_alias="TERRASCAN_REQUESTS_PER_MINUTE")
    map_tiles_per_minute: int = Field(
        default=1200, validation_alias="TERRASCAN_MAP_TILES_PER_MINUTE"
    )
    user_jobs_per_day: int = Field(default=10, validation_alias="TERRASCAN_USER_JOBS_PER_DAY")
    user_running_jobs: int = Field(default=2, validation_alias="TERRASCAN_USER_RUNNING_JOBS")
    jobs_per_day: int = Field(default=100, validation_alias="TERRASCAN_JOBS_PER_DAY")

    @model_validator(mode="after")
    def _check_sign_in(self) -> Self:
        """Refuse to start with sign-in switched off or half configured."""
        if self.auth_disabled:
            if not self.is_local:
                raise ValueError("AUTH_DISABLED is only allowed with ENV=local")
            return self
        if not (self.auth_issuer and self.auth_audience and self.auth_jwks_url):
            raise ValueError(
                "set TERRASCAN_AUTH_ISSUER, TERRASCAN_AUTH_AUDIENCE and TERRASCAN_AUTH_JWKS_URL"
            )
        if urlsplit(self.auth_jwks_url).scheme != "https":
            raise ValueError("TERRASCAN_AUTH_JWKS_URL must use https")
        return self

    @model_validator(mode="after")
    def _check_origins(self) -> Self:
        for origin in self.cors_origins:
            parts = urlsplit(origin)
            if parts.scheme != "https" or not parts.hostname or "*" in origin or parts.path:
                raise ValueError("TERRASCAN_CORS_ORIGINS takes exact https origins, no wildcard")
        return self

    @property
    def is_local(self) -> bool:
        return self.env == "local"

    @property
    def allowed_origins(self) -> list[str]:
        return [*self.cors_origins, *(LOCAL_ORIGINS if self.is_local else ())]

    def sqlalchemy_url(self) -> URL:
        return parse_url(self.database_url, self.database_host)
