from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str
    redis_url: str

    # Render sets RENDER_EXTERNAL_URL for us, so BASE_URL is only needed
    # locally or when using a custom domain.
    base_url: str = Field(
        default="http://localhost:8000",
        validation_alias=AliasChoices("BASE_URL", "RENDER_EXTERNAL_URL"),
    )

    short_code_length: int = Field(default=6, ge=4, le=30)
    cache_ttl_seconds: int = Field(default=3600, ge=1)

    # How many links one IP address may create per minute (0 = no limit).
    rate_limit_per_minute: int = Field(default=10, ge=0)

    # Behind a proxy, every request seems to come from the proxy itself. This
    # names the header holding the real client IP. Only set it to a header your
    # proxy always overwrites, otherwise clients can fake it.
    client_ip_header: str | None = None

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("database_url")
    @classmethod
    def use_psycopg_driver(cls, value: str) -> str:
        """Hosts hand out postgres:// or postgresql:// URLs; name our driver."""
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return "postgresql+psycopg://" + value.removeprefix(prefix)
        return value

    @field_validator("base_url")
    @classmethod
    def strip_trailing_slash(cls, value: str) -> str:
        return value.rstrip("/")


settings = Settings()
