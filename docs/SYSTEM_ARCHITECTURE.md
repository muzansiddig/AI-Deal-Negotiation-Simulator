# NexaNegotiation — System Architecture

## 1. Architectural Style
NexaNegotiation is built as a **Layered Modular Monolith** with PostgreSQL as the single source of truth.

```mermaid
flowchart LR
    SPA["React + TypeScript + Vite Frontend"] -->|JWT + X-Organization-Id| API["FastAPI /api/v1 Layer"]
    API --> APP["Application / Use-Case Layer"]
    APP --> DOM["Pure Domain Layer (Zero IO)"]
    APP --> INFRA["SQLAlchemy 2.x + PostgreSQL RLS"]
    INFRA --> PG[("PostgreSQL 16 (nexa_app NOBYPASSRLS)")]
```

## 2. Layer Responsibilities
1. **API Layer (`backend/app/api/v1`)**: HTTP parsing, Pydantic validation, JWT authentication, tenant context resolution, RBAC permission dependency checks, and response serialization. Contains zero business rules.
2. **Application Layer (`backend/app/application`)**: Transaction orchestration, domain rule invocation, and append-only audit event recording.
3. **Domain Layer (`backend/app/domain`)**: Pure Python business rules (policy validation, plan limits, and upcoming negotiation engine). Zero framework or DB imports.
4. **Infrastructure Layer (`backend/app/infrastructure`)**: SQLAlchemy 2.x ORM models, Alembic migrations, PostgreSQL RLS context helpers, and encrypted credential storage.

## 3. Multi-Tenant Isolation Model (Defense-in-Depth)
- **Role separation:** `nexa_admin` runs Alembic DDL migrations; runtime queries execute as `nexa_app` (`NOSUPERUSER NOBYPASSRLS`).
- **Transaction-scoped RLS:** `set_db_tenant_context()` executes `set_config('app.current_org_id', ..., true)` inside each transaction.
- **Fail-closed default:** When `app.current_org_id` is unset, tenant-owned tables (`organization_policies`, `invitations`, `audit_logs`, `background_jobs`) return 0 rows and reject writes.
