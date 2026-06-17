from collections import defaultdict, deque
from time import time

import redis
from fastapi import HTTPException, Request, Response, status

from app.core.config import settings


class InMemoryRateLimiter:
    def __init__(self) -> None:
        """Initialize in-memory request buckets for rate limiting."""
        self.storage: dict[str, deque[float]] = defaultdict(deque)

    def hit(self, key: str, limit: int, window_seconds: int) -> tuple[int, int]:
        """Record a request in the sliding window and return count plus retry delay."""
        now = time()
        bucket = self.storage[key]

        while bucket and bucket[0] <= now - window_seconds:
            bucket.popleft()

        if len(bucket) >= limit:
            retry_after = int(window_seconds - (now - bucket[0])) + 1
            return len(bucket), retry_after

        bucket.append(now)
        return len(bucket), 0

    def clear(self) -> None:
        """Clear all in-memory rate-limit buckets."""
        self.storage.clear()


class RedisRateLimiter:
    def __init__(self, redis_url: str) -> None:
        """Create a Redis rate limiter with an in-memory fallback."""
        self.client = redis.Redis.from_url(redis_url, decode_responses=True)
        self.fallback = InMemoryRateLimiter()
        self._used_keys: set[str] = set()

    def hit(self, key: str, limit: int, window_seconds: int) -> tuple[int, int]:
        """Increment a Redis rate-limit counter and return count plus retry delay."""
        try:
            count = int(self.client.incr(key))
            self._used_keys.add(key)
            if count == 1:
                self.client.expire(key, window_seconds)

            if count > limit:
                ttl = int(self.client.ttl(key))
                retry_after = ttl if ttl > 0 else window_seconds
                return count, retry_after

            return count, 0
        except redis.RedisError:
            return self.fallback.hit(key, limit, window_seconds)

    def clear(self) -> None:
        """Clear tracked Redis rate-limit keys and fallback buckets."""
        try:
            keys = set(self._used_keys)
            keys.update(self.client.scan_iter(match="rate_limit:*"))
            if keys:
                self.client.delete(*keys)
            self._used_keys.clear()
        except redis.RedisError:
            self.fallback.clear()


if settings.cache_backend == "redis":
    rate_limiter = RedisRateLimiter(settings.redis_url)
else:
    rate_limiter = InMemoryRateLimiter()


def _client_ip(request: Request) -> str:
    """Extract the client IP address, honoring x-forwarded-for when present."""
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def rate_limit_public_search(request: Request, response: Response) -> None:
    """Enforce per-minute and per-hour public search limits."""
    ip = _client_ip(request)

    minute_count, minute_retry = rate_limiter.hit(f"rate_limit:{ip}:minute", limit=10, window_seconds=60)
    if minute_retry:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests in the last minute",
            headers={"Retry-After": str(minute_retry)},
        )

    hour_count, hour_retry = rate_limiter.hit(f"rate_limit:{ip}:hour", limit=100, window_seconds=3600)
    if hour_retry:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests in the last hour",
            headers={"Retry-After": str(hour_retry)},
        )

    response.headers["X-RateLimit-Limit-Minute"] = "10"
    response.headers["X-RateLimit-Remaining-Minute"] = str(max(0, 10 - minute_count))
    response.headers["X-RateLimit-Limit-Hour"] = "100"
    response.headers["X-RateLimit-Remaining-Hour"] = str(max(0, 100 - hour_count))
