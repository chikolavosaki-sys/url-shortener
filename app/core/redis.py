import logging
import time
from collections.abc import Callable
from typing import Any

import redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry

from app.core.config import settings

logger = logging.getLogger(__name__)

# Short timeouts and no retries: Redis is only an optimisation here, so if it
# is slow or down we want to give up quickly and use PostgreSQL instead.
redis_client: redis.Redis = redis.from_url(
    settings.redis_url,
    decode_responses=True,
    socket_connect_timeout=0.5,
    socket_timeout=0.5,
    health_check_interval=30,
    retry=Retry(NoBackoff(), 0),
)

# Circuit breaker: after a failure, leave Redis alone for a while. Otherwise
# every request during an outage would wait for its own failed connection.
COOLDOWN_SECONDS = 30
_skip_until = 0.0


def try_redis(operation: Callable[[redis.Redis], Any]) -> Any:
    """Run a Redis operation, or return None if Redis is unavailable."""
    global _skip_until
    if time.monotonic() < _skip_until:
        return None
    try:
        return operation(redis_client)
    except RedisError as exc:
        _skip_until = time.monotonic() + COOLDOWN_SECONDS
        logger.warning("Redis failed, skipping it for %ss: %s", COOLDOWN_SECONDS, exc)
        return None
