from datetime import datetime
import json
import logging

from django.conf import settings
import redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)

_redis_client = None
_redis_url = None


def get_redis_client() -> redis.Redis | None:
    """Return a reusable Redis client, or None if initialization fails."""
    global _redis_client, _redis_url

    current_url = settings.REDIS_URL
    if not current_url:
        return None

    if _redis_client is not None and _redis_url == current_url:
        return _redis_client

    try:
        _redis_client = redis.Redis.from_url(
            current_url,
            decode_responses=True,
            socket_connect_timeout=1,
            socket_timeout=1,
        )
        _redis_url = current_url
        return _redis_client
    except (RedisError, ValueError, OSError) as exc:
        logger.warning("Redis client initialization failed: %s", exc)
        return None


def reset_redis_client() -> None:
    """Clear the cached Redis client instance (useful in tests)."""
    global _redis_client, _redis_url
    _redis_client = None
    _redis_url = None


def _cache_key(short_code: str) -> str:
    return f"url:{short_code}"


def get_cached_url(short_code: str) -> dict | None:
    """Fetch cached URL metadata from Redis, falling back to None on error."""
    client = get_redis_client()
    if client is None:
        return None

    try:
        raw_value = client.get(_cache_key(short_code))
        if not raw_value:
            return None

        data = json.loads(raw_value)
        expires_at_raw = data.get("expires_at")
        return {
            "id": data["id"],
            "short_code": data["short_code"],
            "original_url": data["original_url"],
            "expires_at": (
                datetime.fromisoformat(expires_at_raw) if expires_at_raw else None
            ),
        }
    except (RedisError, OSError, ValueError, KeyError, TypeError) as exc:
        logger.warning("Redis cache read failed for %s: %s", short_code, exc)
        return None


def cache_url(url) -> None:
    """Store URL metadata in Redis with a TTL."""
    client = get_redis_client()
    if client is None:
        return

    payload = {
        "id": url.id,
        "short_code": url.short_code,
        "original_url": url.original_url,
        "expires_at": url.expires_at.isoformat() if url.expires_at else None,
    }

    try:
        client.set(
            _cache_key(url.short_code),
            json.dumps(payload),
            ex=settings.URL_CACHE_TTL_SECONDS,
        )
    except (RedisError, OSError) as exc:
        logger.warning("Redis cache write failed for %s: %s", url.short_code, exc)


def invalidate_cached_url(short_code: str) -> None:
    """Remove a short URL from Redis cache."""
    client = get_redis_client()
    if client is None:
        return

    try:
        client.delete(_cache_key(short_code))
    except (RedisError, OSError) as exc:
        logger.warning(
            "Redis cache invalidation failed for %s: %s", short_code, exc
        )
