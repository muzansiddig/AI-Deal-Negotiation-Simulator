"""Transactional Outbox & Background Job Processor using PostgreSQL FOR UPDATE SKIP LOCKED."""

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.domain.reliability.retry_policy import (
    JobHandler,
    RetryPolicy,
    execute_single_job_in_memory,
)
from app.infrastructure.db.models import BackgroundJob
from app.infrastructure.db.session import clear_db_tenant_context, set_db_tenant_context


def enqueue_background_job(
    db: Session,
    *,
    organization_id: UUID,
    job_type: str,
    payload: dict[str, Any],
    max_attempts: int = 5,
    run_after: datetime | None = None,
) -> BackgroundJob:
    """Enqueue a transactional outbox job inside the caller's active RLS-bound DB transaction."""
    job = BackgroundJob(
        organization_id=organization_id,
        job_type=job_type.strip(),
        payload_json=payload,
        status="PENDING",
        attempts=0,
        max_attempts=max(1, max_attempts),
        run_after=run_after or datetime.now(timezone.utc),
    )
    db.add(job)
    return job


def process_pending_jobs_batch(
    db: Session,
    *,
    organization_id: UUID,
    handlers: dict[str, JobHandler],
    batch_size: int = 10,
    retry_policy: RetryPolicy = RetryPolicy(),
) -> dict[str, int]:
    """Claim up to `batch_size` due jobs for an organization using `FOR UPDATE SKIP LOCKED`."""
    now = datetime.now(timezone.utc)
    set_db_tenant_context(db, organization_id=organization_id)
    jobs = list(
        db.scalars(
            select(BackgroundJob)
            .where(
                BackgroundJob.organization_id == organization_id,
                BackgroundJob.status == "PENDING",
                or_(BackgroundJob.run_after.is_(None), BackgroundJob.run_after <= now),
            )
            .order_by(BackgroundJob.created_at.asc())
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        ).all()
    )

    counts = {"SUCCEEDED": 0, "PENDING": 0, "DEAD_LETTER": 0}
    for job in jobs:
        final_status = execute_single_job_in_memory(
            job,
            handlers=handlers,
            db=db,
            set_tenant_fn=lambda s, oid: set_db_tenant_context(s, organization_id=oid),
            clear_tenant_fn=clear_db_tenant_context,
            retry_policy=retry_policy,
            now=now,
        )
        counts[final_status] = counts.get(final_status, 0) + 1

    # Re-bind tenant RLS context to flush updated job statuses cleanly before commit
    set_db_tenant_context(db, organization_id=organization_id)
    db.flush()
    db.commit()
    clear_db_tenant_context(db)
    return counts
