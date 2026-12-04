"""Redis client lifecycle and health-check helpers."""

from redis.asyncio import Redis
from redis.exceptions import RedisError


def create_redis_client(redis_url: str) -> Redis:
    """Create an async Redis client configured from a connection URL."""
    return Redis.from_url(redis_url, decode_responses=True)


async def check_redis_health(redis_client: Redis | None) -> str:
    """Ping Redis and return 'connected' or 'unavailable'."""
    if redis_client is None:
        return "unavailable"
    try:
        is_alive = await redis_client.ping()
        return "connected" if is_alive else "unavailable"
    except RedisError:
        return "unavailable"
