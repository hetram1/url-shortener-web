import logging

from django.conf import settings
from redis.exceptions import RedisError

from .cache import get_redis_client

logger = logging.getLogger(__name__)

RATE_LIMIT_PREFIX = "rate-limit:url-create"


def check_rate_limit(client_ip: str | None) -> dict:
    """
    Fixed-window Redis rate limiter for URL creation.
    Fails open if Redis is unavailable so URL creation keeps working.
    """
    max_requests = settings.RATE_LIMIT_MAX_REQUESTS
    window_seconds = settings.RATE_LIMIT_WINDOW_SECONDS

    client = get_redis_client()
    if client is None:
        return {
            "allowed": True,
            "limit": max_requests,
            "remaining": max_requests,
            "retry_after": 0,
        }

    key = f"{RATE_LIMIT_PREFIX}:{client_ip or 'unknown'}"

    try:
        current_count = client.incr(key)
        if current_count == 1:
            client.expire(key, window_seconds)

        allowed = current_count <= max_requests
        remaining = max(0, max_requests - current_count)

        retry_after = 0
        if not allowed:
            ttl = client.ttl(key)
            retry_after = max(0, ttl) if ttl is not None else window_seconds

        return {
            "allowed": allowed,
            "limit": max_requests,
            "remaining": remaining,
            "retry_after": retry_after,
        }
    except (RedisError, OSError) as exc:
        logger.warning("Rate limiter failed, allowing request: %s", exc)
        return {
            "allowed": True,
            "limit": max_requests,
            "remaining": max_requests,
            "retry_after": 0,
        }
