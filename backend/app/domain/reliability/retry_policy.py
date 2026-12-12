"""Pure domain retry policy, bounded exponential backoff with jitter, and job state transitions.

Zero ORM/DB dependencies so reliability invariants are 100% independently unit-testable.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import random
from typing import Any
from uuid import UUID

from app.core.errors import AppError, ForbiddenError, UnauthorizedError, ValidationDomainError

PERMANENT_ERROR_TYPES = (ValidationDomainError, UnauthorizedError, ForbiddenError, ValueError, KeyError)


@dataclass(frozen=True)
class RetryPolicy:
    base_delay_seconds: float = 2.0
    max_delay_seconds: float = 300.0
    jitter_ratio: float = 0.2


def compute_backoff_seconds(
    attempt: int,
    *,
    policy: RetryPolicy = RetryPolicy(),
    rng: random.Random | None = None,
) -> float:
    """Bounded exponential backoff with jitter: min(max_delay, base * 2^(attempt-1)) * (1 +/- jitter)."""
    exp_delay = min(policy.max_delay_seconds, policy.base_delay_seconds * (2 ** max(0, attempt - 1)))
    if policy.jitter_ratio <= 0:
        return round(exp_delay, 3)
    r = rng or random.Random()
    factor = 1.0 + r.uniform(-policy.jitter_ratio, policy.jitter_ratio)
    return round(max(0.1, exp_delay * factor), 3)


def is_permanent_error(exc: Exception) -> bool:
    if isinstance(exc, PERMANENT_ERROR_TYPES):
        return True
    if isinstance(exc, AppError) and 400 <= exc.status_code < 500 and exc.status_code != 429:
        return True
    return False


JobHandler = Callable[[Any, UUID, dict[str, Any]], dict[str, Any] | None]


def execute_single_job_in_memory(
    job: Any,
    *,
    handlers: dict[str, JobHandler],
    db: Any = None,
    set_tenant_fn: Callable[[Any, UUID], None] | None = None,
    clear_tenant_fn: Callable[[Any], None] | None = None,
    retry_policy: RetryPolicy = RetryPolicy(),
    rng: random.Random | None = None,
    now: datetime | None = None,
) -> str:
    """Execute one claimed job with tenant binding hooks, retry classification, and dead-lettering."""
    ts = now or datetime.now(timezone.utc)
    job.attempts += 1
    job.status = "RUNNING"

    handler = handlers.get(job.job_type)
    if handler is None:
        job.status = "DEAD_LETTER"
        job.last_error = f"Unregistered job_type: {job.job_type}"
        return job.status

    try:
        if db is not None and set_tenant_fn is not None:
            set_tenant_fn(db, job.organization_id)
        handler(db, job.organization_id, dict(job.payload_json or {}))
        job.status = "COMPLETED"
        job.last_error = None
        return job.status
    except Exception as exc:
        job.last_error = f"{type(exc).__name__}: {str(exc)[:500]}"
        if is_permanent_error(exc) or job.attempts >= job.max_attempts:
            job.status = "DEAD_LETTER"
        else:
            delay_s = compute_backoff_seconds(job.attempts, policy=retry_policy, rng=rng)
            job.status = "PENDING"
            job.run_after = ts + timedelta(seconds=delay_s)
        return job.status
    finally:
        if db is not None and clear_tenant_fn is not None:
            clear_tenant_fn(db)
