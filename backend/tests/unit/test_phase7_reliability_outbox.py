from dataclasses import dataclass, field
from datetime import datetime, timezone
import random
import uuid

from app.domain.reliability.retry_policy import (
    RetryPolicy,
    compute_backoff_seconds,
    execute_single_job_in_memory,
    is_permanent_error,
)
from app.core.errors import ConflictError, ForbiddenError, ValidationDomainError


@dataclass
class FakeJob:
    organization_id: uuid.UUID
    job_type: str
    payload_json: dict = field(default_factory=dict)
    status: str = "PENDING"
    attempts: int = 0
    max_attempts: int = 3
    run_after: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    last_error: str | None = None


def test_backoff_bounds_and_error_classification():
    rng = random.Random(42)
    policy = RetryPolicy(base_delay_seconds=2.0, max_delay_seconds=10.0, jitter_ratio=0.1)

    d1 = compute_backoff_seconds(1, policy=policy, rng=rng)
    d2 = compute_backoff_seconds(2, policy=policy, rng=rng)
    d5 = compute_backoff_seconds(5, policy=policy, rng=rng)
    assert 1.8 <= d1 <= 2.2
    assert 3.6 <= d2 <= 4.4
    assert 9.0 <= d5 <= 11.0  # Capped at max_delay_seconds=10 +/- 10%

    assert is_permanent_error(ValidationDomainError("bad offer")) is True
    assert is_permanent_error(ForbiddenError("no perms")) is True
    assert is_permanent_error(ConflictError("stale")) is True
    assert is_permanent_error(TimeoutError("upstream timeout")) is False
    assert is_permanent_error(ConnectionError("network drop")) is False


def test_outbox_worker_retries_transient_errors_and_dead_letters_permanent_or_exhausted():
    org_id = uuid.uuid4()
    seen_orgs: list[uuid.UUID] = []
    calls = {"flaky": 0}

    def flaky_handler(_db, tenant_id, _payload):
        seen_orgs.append(tenant_id)
        calls["flaky"] += 1
        if calls["flaky"] < 2:
            raise TimeoutError("Telegram API 504")
        return {"ok": True}

    def permanent_fail_handler(_db, _tenant_id, _payload):
        raise ValidationDomainError("Invalid chat_id format")

    def always_timeout_handler(_db, _tenant_id, _payload):
        raise TimeoutError("Provider down")

    handlers = {
        "send_telegram": flaky_handler,
        "bad_payload": permanent_fail_handler,
        "down_provider": always_timeout_handler,
    }
    now = datetime(2026, 12, 12, 12, 0, 0, tzinfo=timezone.utc)
    rng = random.Random(100)

    # 1. Transient failure -> rescheduled PENDING with future run_after -> succeeds on attempt 2
    job1 = FakeJob(organization_id=org_id, job_type="send_telegram", max_attempts=3, run_after=now)
    s1 = execute_single_job_in_memory(job1, handlers=handlers, rng=rng, now=now)
    assert s1 == "PENDING"
    assert job1.attempts == 1
    assert job1.run_after > now
    assert "TimeoutError" in (job1.last_error or "")

    s2 = execute_single_job_in_memory(job1, handlers=handlers, rng=rng, now=job1.run_after)
    assert s2 == "COMPLETED"
    assert job1.attempts == 2
    assert job1.last_error is None
    assert seen_orgs == [org_id, org_id]

    # 2. Permanent validation error -> immediately DEAD_LETTER on attempt 1 (never blindly retried)
    job2 = FakeJob(organization_id=org_id, job_type="bad_payload", max_attempts=5, run_after=now)
    assert execute_single_job_in_memory(job2, handlers=handlers, rng=rng, now=now) == "DEAD_LETTER"
    assert job2.attempts == 1

    # 3. Exhausted transient retries -> DEAD_LETTER after max_attempts
    job3 = FakeJob(organization_id=org_id, job_type="down_provider", max_attempts=2, run_after=now)
    assert execute_single_job_in_memory(job3, handlers=handlers, rng=rng, now=now) == "PENDING"
    assert execute_single_job_in_memory(job3, handlers=handlers, rng=rng, now=now) == "DEAD_LETTER"
    assert job3.attempts == 2

    # 4. Unknown job type -> DEAD_LETTER immediately
    job4 = FakeJob(organization_id=org_id, job_type="unknown_type", max_attempts=3, run_after=now)
    assert execute_single_job_in_memory(job4, handlers=handlers, rng=rng, now=now) == "DEAD_LETTER"
