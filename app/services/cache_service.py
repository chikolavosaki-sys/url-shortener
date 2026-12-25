"""Redis cache for short_code -> original_url.

If Redis is unavailable, reads look like a cache miss and writes are skipped,
so the app gets slower but keeps working.
"""

from app.core.config import settings
from app.core.redis import try_redis

CACHE_PREFIX = "url:"


def get_cached_url(short_code: str) -> str | None:
    return try_redis(lambda r: r.get(f"{CACHE_PREFIX}{short_code}"))


def set_cached_url(
    short_code: str, original_url: str, max_ttl: int | None = None
) -> None:
    """Cache a link. max_ttl stops it outliving the link's own expiry."""
    ttl = settings.cache_ttl_seconds
    if max_ttl is not None:
        ttl = min(ttl, max_ttl)
    if ttl >= 1:
        try_redis(lambda r: r.set(f"{CACHE_PREFIX}{short_code}", original_url, ex=ttl))
