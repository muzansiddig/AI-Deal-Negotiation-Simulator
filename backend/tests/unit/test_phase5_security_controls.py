import pytest
from starlette.requests import Request

from app.core.config import Settings
from app.core.security_middleware import (
    RateLimitRule,
    SlidingWindowRateLimiter,
    check_content_length,
)


def test_production_secret_guard_blocks_dev_defaults_and_short_secrets():
    dev_settings = Settings(APP_ENV="development")
    dev_settings.validate_production_security()  # Allowed in development

    prod_bad_jwt = Settings(
        APP_ENV="production",
        JWT_SECRET_KEY="dev-only-jwt-secret-key-change-in-production-32bytes",
        CREDENTIALS_ENCRYPTION_KEY="S" * 40,
    )
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        prod_bad_jwt.validate_production_security()

    prod_bad_enc = Settings(
        APP_ENV="production",
        JWT_SECRET_KEY="J" * 40,
        CREDENTIALS_ENCRYPTION_KEY="short-key",
    )
    with pytest.raises(RuntimeError, match="CREDENTIALS_ENCRYPTION_KEY"):
        prod_bad_enc.validate_production_security()

    prod_valid = Settings(
        APP_ENV="production",
        JWT_SECRET_KEY="A" * 48,
        CREDENTIALS_ENCRYPTION_KEY="B" * 48,
    )
    prod_valid.validate_production_security()


def test_sliding_window_rate_limiter_enforces_burst_ceiling_and_recovers():
    limiter = SlidingWindowRateLimiter(
        rules=(RateLimitRule("/api/v1/auth/login", max_requests=3, window_seconds=60),)
    )

    assert limiter.check(client_key="1.2.3.4", path="/api/v1/auth/login", now=100.0) == (True, 0)
    assert limiter.check(client_key="1.2.3.4", path="/api/v1/auth/login", now=101.0) == (True, 0)
    assert limiter.check(client_key="1.2.3.4", path="/api/v1/auth/login", now=102.0) == (True, 0)

    # 4th request inside 60s window blocked
    allowed, retry_after = limiter.check(client_key="1.2.3.4", path="/api/v1/auth/login", now=103.0)
    assert allowed is False
    assert retry_after >= 50

    # Different IP is unaffected
    assert limiter.check(client_key="9.9.9.9", path="/api/v1/auth/login", now=103.0) == (True, 0)

    # Window slides past 160s -> allowed again
    assert limiter.check(client_key="1.2.3.4", path="/api/v1/auth/login", now=161.0) == (True, 0)


def test_content_length_guard_rejects_oversized_and_invalid_headers():
    def _make_req(content_length: str | None) -> Request:
        headers = []
        if content_length is not None:
            headers.append((b"content-length", content_length.encode("ascii")))
        scope = {"type": "http", "method": "POST", "path": "/api/v1/deals", "headers": headers}
        return Request(scope)

    assert check_content_length(_make_req(None), max_bytes=1024) is None
    assert check_content_length(_make_req("512"), max_bytes=1024) is None

    too_big = check_content_length(_make_req("2048"), max_bytes=1024)
    assert too_big is not None
    assert too_big.status_code == 413

    malformed = check_content_length(_make_req("not-a-number"), max_bytes=1024)
    assert malformed is not None
    assert malformed.status_code == 400
