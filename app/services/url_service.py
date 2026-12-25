import secrets
import string
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.url import URL
from app.schemas.url import RESERVED_CODES, URLCreate
from app.services.cache_service import get_cached_url, set_cached_url

ALPHABET = string.ascii_letters + string.digits
MAX_ATTEMPTS = 5


class CodeTakenError(Exception):
    """The requested custom code already exists."""


class CodeGenerationError(Exception):
    """No free random code was found after several attempts."""


class LinkExpiredError(Exception):
    """The link exists but its expiry time has passed."""


def _generate_code() -> str:
    while True:
        code = "".join(
            secrets.choice(ALPHABET) for _ in range(settings.short_code_length)
        )
        if code.lower() not in RESERVED_CODES:
            return code


def create_short_url(db: Session, payload: URLCreate) -> URL:
    """Insert first and let the UNIQUE index reject duplicates.

    Checking "is this code free?" before inserting leaves a gap in which
    another request can take the same code. The database has no such gap.
    """
    expires_at = None
    if payload.expires_in_days is not None:
        expires_at = datetime.now(UTC) + timedelta(days=payload.expires_in_days)

    for _ in range(MAX_ATTEMPTS):
        url_obj = URL(
            original_url=str(payload.original_url),
            short_code=payload.custom_code or _generate_code(),
            expires_at=expires_at,
        )
        db.add(url_obj)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            if payload.custom_code:
                raise CodeTakenError(payload.custom_code) from None
            continue
        return url_obj

    raise CodeGenerationError


def resolve_url(db: Session, short_code: str) -> str | None:
    """Return the original URL: Redis first, then PostgreSQL."""
    cached = get_cached_url(short_code)
    if cached is not None:
        return cached

    url_obj = get_url(db, short_code)
    if url_obj is None:
        return None

    seconds_left = None
    if url_obj.expires_at is not None:
        remaining = url_obj.expires_at - datetime.now(UTC)
        if remaining <= timedelta(0):
            raise LinkExpiredError
        seconds_left = int(remaining.total_seconds())

    set_cached_url(short_code, url_obj.original_url, max_ttl=seconds_left)
    return url_obj.original_url


def get_url(db: Session, short_code: str) -> URL | None:
    return db.scalar(select(URL).where(URL.short_code == short_code))
