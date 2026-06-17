import json
from time import time
from typing import Any

import redis

from app.core.config import settings


class MemoryCache:
    def __init__(self) -> None:
        """Initialize the in-process cache store."""
        self._store: dict[str, tuple[Any, float]] = {}

    def get(self, key: str) -> Any | None:
        """Return a cached value when present and not expired."""
        item = self._store.get(key)
        if item is None:
            return None

        value, expires_at = item
        if expires_at <= time():
            self._store.pop(key, None)
            return None
        return value

    def set(self, key: str, value: Any, ttl_seconds: int) -> None:
        """Store a value with an absolute expiration time."""
        self._store[key] = (value, time() + ttl_seconds)

    def delete(self, key: str) -> None:
        """Remove one cached value if it exists."""
        self._store.pop(key, None)

    def clear(self) -> None:
        """Remove all values from the in-process cache."""
        self._store.clear()

    def health_status(self) -> dict[str, str]:
        """Report the memory cache backend as healthy."""
        return {
            "backend": "memory",
            "status": "ok",
        }


class RedisCache:
    def __init__(self, redis_url: str) -> None:
        """Create a Redis cache client with an in-memory fallback."""
        self.client = redis.Redis.from_url(redis_url, decode_responses=True)
        self.fallback = MemoryCache()
        self._used_keys: set[str] = set()

    def get(self, key: str) -> Any | None:
        """Read a JSON value from Redis, falling back to memory on Redis errors."""
        try:
            value = self.client.get(key)
            if value is None:
                return None
            return json.loads(value)
        except redis.RedisError:
            return self.fallback.get(key)

    def set(self, key: str, value: Any, ttl_seconds: int) -> None:
        """Write a JSON value to Redis, falling back to memory on Redis errors."""
        try:
            self.client.setex(key, ttl_seconds, json.dumps(value))
            self._used_keys.add(key)
        except redis.RedisError:
            self.fallback.set(key, value, ttl_seconds)

    def delete(self, key: str) -> None:
        """Delete a cached value from Redis and fallback storage."""
        try:
            self.client.delete(key)
            self._used_keys.discard(key)
        except redis.RedisError:
            self.fallback.delete(key)

    def clear(self) -> None:
        """Clear keys tracked by this cache instance."""
        try:
            if self._used_keys:
                self.client.delete(*self._used_keys)
            self._used_keys.clear()
        except redis.RedisError:
            self.fallback.clear()

    def health_status(self) -> dict[str, str]:
        """Check Redis connectivity and report fallback status on errors."""
        try:
            pong = self.client.ping()
            return {
                "backend": "redis",
                "status": "ok" if pong else "error",
            }
        except redis.RedisError:
            return {
                "backend": "redis",
                "status": "fallback",
            }


if settings.cache_backend == "redis":
    cache = RedisCache(settings.redis_url)
else:
    cache = MemoryCache()
