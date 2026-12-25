import time

import redis
from fastapi import HTTPException, Request

from app.core.config import settings
from app.core.redis import try_redis

WINDOW_SECONDS = 60


def _client_ip(request: Request) -> str:
    if settings.client_ip_header:
        ip = request.headers.get(settings.client_ip_header)
        if ip:
            return ip
    return request.client.host if request.client else "unknown"


def limit_link_creation(request: Request) -> None:
    """Fixed-window rate limit: count requests per IP in each minute."""
    if settings.rate_limit_per_minute == 0:
        return

    now = time.time()
    window = int(now // WINDOW_SECONDS)
    key = f"ratelimit:{_client_ip(request)}:{window}"

    def count_request(r: redis.Redis) -> int:
        # INCR is atomic, so the count stays right with many app servers.
        with r.pipeline() as pipe:
            pipe.incr(key)
            pipe.expire(key, WINDOW_SECONDS * 2)
            return pipe.execute()[0]

    count = try_redis(count_request)

    # None means Redis is down. Allow the request: a cache outage should not
    # stop people creating links.
    if count is not None and count > settings.rate_limit_per_minute:
        retry_after = int((window + 1) * WINDOW_SECONDS - now) + 1
        raise HTTPException(
            status_code=429,
            detail="Too many links created. Please wait a minute and try again.",
            headers={"Retry-After": str(retry_after)},
        )
