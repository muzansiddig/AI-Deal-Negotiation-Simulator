"""Application-layer security controls: sliding-window rate limiter and request size guard."""

from collections import deque
from dataclasses import dataclass
import threading
import time

from fastapi import Request
from fastapi.responses import JSONResponse

from app.core.logging import request_id_ctx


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
    """Thread-safe sliding-window rate limiter keyed by (client_ip, rule_prefix)."""

    def __init__(self, rules: tuple[RateLimitRule, ...] = DEFAULT_RATE_LIMIT_RULES) -> None:
        self.rules = rules
        self._lock = threading.Lock()
        self._buckets: dict[tuple[str, str], deque[float]] = {}

    def match_rule(self, path: str) -> RateLimitRule | None:
        for rule in self.rules:
            if path.startswith(rule.path_prefix):
                return rule
        return None

    def check(self, *, client_key: str, path: str, now: float | None = None) -> tuple[bool, int]:
        rule = self.match_rule(path)
        if rule is None:
            return True, 0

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

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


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
