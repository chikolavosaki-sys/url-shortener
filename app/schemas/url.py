from datetime import datetime
from typing import Annotated
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator

from app.core.config import settings

# Paths the app itself uses. A short link with one of these names would never
# be reachable, because the app's own page would answer first.
RESERVED_CODES = {"docs", "redoc", "health", "shorten", "static", "stats"}


class URLCreate(BaseModel):
    original_url: HttpUrl
    custom_code: Annotated[
        str | None, Field(min_length=2, max_length=30, pattern=r"^[A-Za-z0-9_-]+$")
    ] = None
    expires_in_days: Annotated[int | None, Field(ge=1, le=365)] = None

    @field_validator("original_url")
    @classmethod
    def not_our_own_site(cls, value: HttpUrl) -> HttpUrl:
        """A link to this site could redirect to itself forever."""
        own = urlsplit(settings.base_url)
        own_port = own.port or (443 if own.scheme == "https" else 80)
        if (value.host, value.port) == (own.hostname, own_port):
            raise ValueError("Links to this site cannot be shortened")
        return value

    @field_validator("custom_code")
    @classmethod
    def not_reserved(cls, value: str | None) -> str | None:
        if value is not None and value.lower() in RESERVED_CODES:
            raise ValueError("This code is reserved")
        return value


class URLStats(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    short_code: str
    original_url: str
    clicks: int
    created_at: datetime
    expires_at: datetime | None


class URLResponse(URLStats):
    short_url: str
