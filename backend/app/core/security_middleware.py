"""Application-layer security controls: Redis-backed sliding-window rate limiter
(with automatic in-memory fallback for local dev) and request size guard."""

from collections import deque
from dataclasses import dataclass
import logging
import threading
import time
from typing import Any
import uuid

from fastapi import Request
from fastapi.responses import JSONResponse

from app.core.logging import request_id_ctx

logger = logging.getLogger("nexanegotiation.ratelimit")


@dataclass(frozen=True)
class RateLimitRule:
    path_prefix: str
    max_requests: int
    window_seconds: int


DEFAULT_RATE_LIMIT_RULES: tuple[RateLimitRule, ...] = (
    RateLimitRule("/api/v1/auth/login", max_requests=20, window_seconds=60),
    RateLimitRule("/api/v1/auth/register", max_requests=10, window_seconds=60),
    RateLimitRule("/api/v1/auth/refresh", max_requests=30, window_seconds=60),
    RateLimitRule("/api/v1/webhooks/", max_requests=120, window_seconds=60),
)


class SlidingWindowRateLimiter:
    """Sliding-window rate limiter backed by Redis when configured, falling back safely to in-memory."""

    def __init__(
        self,
        rules: tuple[RateLimitRule, ...] = DEFAULT_RATE_LIMIT_RULES,
        *,
        redis_url: str | None = None,
        redis_client: Any | None = None,
        key_prefix: str = "nexa:rl",
    ) -> None:
        self.rules = rules
        self.key_prefix = key_prefix
        self._lock = threading.Lock()
        self._buckets: dict[tuple[str, str], deque[float]] = {}
        self._redis: Any | None = redis_client
        self._backend_mode = "redis" if redis_client is not None else "memory"

        if self._redis is None and redis_url:
            self._init_redis(redis_url)

    def _init_redis(self, redis_url: str) -> None:
        try:
            import redis

            client = redis.Redis.from_url(
                redis_url,
                decode_responses=True,
                socket_connect_timeout=1.5,
                socket_timeout=1.5,
            )
            client.ping()
            self._redis = client
            self._backend_mode = "redis"
        except Exception as exc:
            logger.warning("Redis rate limiter unavailable (%s); falling back to in-memory rate limiter.", exc)
            self._redis = None
            self._backend_mode = "memory"

    @property
    def backend_mode(self) -> str:
        return self._backend_mode

    def match_rule(self, path: str) -> RateLimitRule | None:
        for rule in self.rules:
            if path.startswith(rule.path_prefix):
                return rule
        return None

    def _check_memory(self, *, client_key: str, rule: RateLimitRule, now: float | None) -> tuple[bool, int]:
        ts = time.monotonic() if now is None else now
        cutoff = ts - rule.window_seconds
        bucket_key = (client_key, rule.path_prefix)

        with self._lock:
            q = self._buckets.setdefault(bucket_key, deque())
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= rule.max_requests:
                retry_after = max(1, int(rule.window_seconds - (ts - q[0])))
                return False, retry_after
            q.append(ts)
            return True, 0

    def _check_redis(self, *, client_key: str, rule: RateLimitRule, now: float | None) -> tuple[bool, int]:
        assert self._redis is not None
        ts = time.time() if now is None else float(now)
        cutoff = ts - rule.window_seconds
        key = f"{self.key_prefix}:{rule.path_prefix}:{client_key}"

        pipe = self._redis.pipeline()
        pipe.zremrangebyscore(key, "-inf", cutoff)
        pipe.zcard(key)
        pipe.zrange(key, 0, 0, withscores=True)
        _, current_count, oldest = pipe.execute()

        if int(current_count) >= rule.max_requests:
            oldest_ts = float(oldest[0][1]) if oldest else ts
            retry_after = max(1, int(rule.window_seconds - (ts - oldest_ts)))
            return False, retry_after

        member = f"{ts:.6f}:{uuid.uuid4().hex[:8]}"
        pipe = self._redis.pipeline()
        pipe.zadd(key, {member: ts})
        pipe.expire(key, rule.window_seconds + 5)
        pipe.execute()
        return True, 0

    def check(self, *, client_key: str, path: str, now: float | None = None) -> tuple[bool, int]:
        rule = self.match_rule(path)
        if rule is None:
            return True, 0

        if self._redis is not None:
            try:
                return self._check_redis(client_key=client_key, rule=rule, now=now)
            except Exception as exc:
                logger.warning("Redis rate limiter error (%s); falling back to in-memory bucket.", exc)
                self._backend_mode = "memory"

        return self._check_memory(client_key=client_key, rule=rule, now=now)

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()
        if self._redis is not None:
            try:
                keys = list(self._redis.scan_iter(match=f"{self.key_prefix}:*"))
                if keys:
                    self._redis.delete(*keys)
            except Exception:
                pass


def check_content_length(request: Request, *, max_bytes: int) -> JSONResponse | None:
    raw_len = request.headers.get("content-length")
    if not raw_len:
        return None
    try:
        size = int(raw_len)
    except ValueError:
        return JSONResponse(
            status_code=400,
            content={
                "error": {
                    "code": "INVALID_CONTENT_LENGTH",
                    "message": "Invalid Content-Length header.",
                    "request_id": request_id_ctx.get(),
                }
            },
        )
    if size > max_bytes:
        return JSONResponse(
            status_code=413,
            content={
                "error": {
                    "code": "PAYLOAD_TOO_LARGE",
                    "message": f"Request payload exceeds maximum allowed size of {max_bytes} bytes.",
                    "request_id": request_id_ctx.get(),
                }
            },
        )
    return None
