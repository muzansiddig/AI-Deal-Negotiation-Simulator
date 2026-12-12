import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.logging import configure_logging, organization_id_ctx, request_id_ctx
from app.core.security_middleware import SlidingWindowRateLimiter, check_content_length
from app.infrastructure.db.session import SessionLocal

configure_logging()
logger = logging.getLogger("nexanegotiation.http")
settings = get_settings()
settings.validate_production_security()
rate_limiter = SlidingWindowRateLimiter(redis_url=settings.redis_url or None)

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    openapi_url=f"{settings.api_v1_prefix}/openapi.json",
    docs_url=f"{settings.api_v1_prefix}/docs",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_context_middleware(request: Request, call_next):
    req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    req_token = request_id_ctx.set(req_id)
    org_token = organization_id_ctx.set(None)
    start = time.perf_counter()
    try:
        size_error = check_content_length(request, max_bytes=settings.max_request_body_bytes)
        if size_error is not None:
            size_error.headers["X-Request-ID"] = req_id
            return size_error

        if settings.rate_limit_enabled:
            client_ip = request.client.host if request.client else "unknown"
            allowed, retry_after = rate_limiter.check(client_key=client_ip, path=request.url.path)
            if not allowed:
                return JSONResponse(
                    status_code=429,
                    headers={"Retry-After": str(retry_after), "X-Request-ID": req_id},
                    content={
                        "error": {
                            "code": "RATE_LIMIT_EXCEEDED",
                            "message": "Too many requests. Please retry after the cooldown window.",
                            "request_id": req_id,
                        }
                    },
                )

        response = await call_next(request)
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        response.headers["X-Request-ID"] = req_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        logger.info("%s %s -> %s (%.2fms)", request.method, request.url.path, response.status_code, duration_ms)
        return response
    finally:
        request_id_ctx.reset(req_token)
        organization_id_ctx.reset(org_token)


@app.exception_handler(AppError)
async def app_error_handler(_request: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": exc.code,
                "message": exc.message,
                "request_id": request_id_ctx.get(),
            }
        },
    )


@app.get(f"{settings.api_v1_prefix}/health", tags=["health"])
def health_check() -> dict:
    db_ok = False
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
            db_ok = True
    except Exception:
        db_ok = False
    return {
        "status": "ok" if db_ok else "degraded",
        "database": "connected" if db_ok else "unreachable",
        "rate_limiter": rate_limiter.backend_mode,
        "environment": settings.app_env,
        "request_id": request_id_ctx.get(),
    }


app.include_router(api_router, prefix=settings.api_v1_prefix)
