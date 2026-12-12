"""Standalone RLS-safe Transactional Outbox Worker entrypoint.

Runs as its own container (`nexa-worker`) in `docker-compose.yml`:
1. Discovers organization IDs with due PENDING jobs via narrow SECURITY DEFINER `list_orgs_with_due_jobs`.
2. Binds strict PostgreSQL RLS context per organization and processes jobs via `FOR UPDATE SKIP LOCKED`.
3. Writes a liveness heartbeat timestamp to `/tmp/worker_heartbeat` for Docker healthcheck.
4. Shuts down gracefully on SIGTERM / SIGINT.
"""

from __future__ import annotations

import logging
from pathlib import Path
import signal
import time
from typing import Any
from uuid import UUID

from sqlalchemy import text

from app.application.channel_service import send_channel_outbound_message
from app.application.outbox_worker import process_pending_jobs_batch
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.domain.reliability.retry_policy import JobHandler, RetryPolicy
from app.infrastructure.db.session import SessionLocal, clear_db_tenant_context

configure_logging()
logger = logging.getLogger("nexanegotiation.worker")

HEARTBEAT_PATH = Path("/tmp/worker_heartbeat")
_shutdown_requested = False


def _handle_signal(signum: int, _frame: Any) -> None:
    global _shutdown_requested
    logger.info("Worker received signal %s; shutting down cleanly after current cycle.", signum)
    _shutdown_requested = True


def _handle_outbound_dispatch(db: Any, organization_id: UUID, payload: dict[str, Any]) -> None:
    send_channel_outbound_message(
        db,
        organization_id=organization_id,
        actor_user_id=UUID(str(payload["actor_user_id"])),
        account_id=UUID(str(payload["account_id"])),
        conversation_id=UUID(str(payload["conversation_id"])),
        content=str(payload["content"]),
        live_delivery=bool(payload.get("live_delivery", False)),
    )


def _handle_health_ping(_db: Any, _organization_id: UUID, _payload: dict[str, Any]) -> None:
    return None


DEFAULT_HANDLERS: dict[str, JobHandler] = {
    "channel.outbound_dispatch": _handle_outbound_dispatch,
    "noop.health_ping": _handle_health_ping,
}


def run_worker_cycle(
    *,
    handlers: dict[str, JobHandler] | None = None,
    batch_size: int = 10,
    heartbeat_path: Path | None = HEARTBEAT_PATH,
) -> dict[str, int]:
    """Execute one RLS-isolated outbox poll cycle across all orgs with due jobs."""
    totals = {"orgs_scanned": 0, "SUCCEEDED": 0, "PENDING": 0, "DEAD_LETTER": 0}
    active_handlers = handlers or DEFAULT_HANDLERS

    with SessionLocal() as db:
        clear_db_tenant_context(db)
        org_rows = db.execute(text("SELECT organization_id FROM list_orgs_with_due_jobs(:lim)"), {"lim": 50}).all()
        org_ids = [r[0] if isinstance(r[0], UUID) else UUID(str(r[0])) for r in org_rows]
        db.commit()

    for org_id in org_ids:
        totals["orgs_scanned"] += 1
        with SessionLocal() as db:
            counts = process_pending_jobs_batch(
                db,
                organization_id=org_id,
                handlers=active_handlers,
                batch_size=batch_size,
                retry_policy=RetryPolicy(),
            )
            for k in ("SUCCEEDED", "PENDING", "DEAD_LETTER"):
                totals[k] += counts.get(k, 0)

    if heartbeat_path is not None:
        try:
            heartbeat_path.write_text(f"{time.time():.3f}\n", encoding="utf-8")
        except OSError:
            pass

    return totals


def main() -> None:
    settings = get_settings()
    settings.validate_production_security()
    poll_interval = max(0.5, float(settings.worker_poll_interval_seconds))

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)
    logger.info("NexaNegotiation outbox worker started (poll_interval=%.1fs).", poll_interval)

    while not _shutdown_requested:
        try:
            totals = run_worker_cycle()
            if totals["orgs_scanned"] > 0:
                logger.info("Worker processed outbox batch: %s", totals)
        except Exception as exc:
            logger.exception("Worker poll cycle failed: %s", exc)
        time.sleep(poll_interval)

    logger.info("NexaNegotiation outbox worker stopped cleanly.")


if __name__ == "__main__":
    main()
