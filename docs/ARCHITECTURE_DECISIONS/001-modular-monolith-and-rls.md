# ADR-001: Modular Monolith with PostgreSQL RLS & Transactional Job Table

- **Status:** Accepted
- **Date:** 2026-12-07

## Context
NexaNegotiation requires strict multi-tenant data isolation, ACID consistency across negotiations/approvals/audit logs, and maintainable velocity for a lean engineering team.

## Decision
1. Deploy as a **layered modular monolith** (`backend/` FastAPI + `frontend/` React/TS) backed by **PostgreSQL 16**.
2. Enforce tenant isolation at **both** the application layer (verified `TenantContext` + RBAC) and database layer (**PostgreSQL Row-Level Security** via a dedicated `nexa_app` `NOBYPASSRLS` role).
3. Defer Redis, Celery, and `pgvector` until real workload measurements justify operational complexity; use a PostgreSQL transactional `background_jobs` table (`SKIP LOCKED`) for async work first.

## Consequences
- **Pros:** Zero cross-service distributed transaction bugs; fail-closed database isolation; simple 2-service local Docker setup; easy future extraction of worker/queue adapters behind interfaces.
- **Cons:** High-volume background fan-out (>1,000 jobs/sec) will later require migrating the queue adapter to Redis/Celery/ARQ.
