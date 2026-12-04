"""
services/cache.py - Azure Cache for Redis (used for per-user rate limits).
REDIS_URL should come from Key Vault (through App Configuration).
"""

import redis.asyncio as redis

from app.config import Settings


class RedisCache:
    def __init__(self, settings: Settings):
        # decode_responses=True: get Python strings back instead of bytes.
        self.client = redis.from_url(settings.redis_url, decode_responses=True)

    async def incr(self, key: str, ttl_seconds: int) -> int:
        """Adds 1 to a counter that disappears after ttl_seconds. Returns the new value."""
        value = await self.client.incr(key)
        if value == 1:
            await self.client.expire(key, ttl_seconds)   # Start the time window on the first hit
        return int(value)

    async def close(self) -> None:
        await self.client.aclose()
