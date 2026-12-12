# Existing Architecture Audit — Phase Zero Baseline

## 1. High-Level Topology
NexaNegotiation is structured as a **layered modular monolith** (no unnecessary microservices) with a React/TypeScript SPA frontend and a single PostgreSQL 16 database:

```mermaid
flowchart LR
    UI["React 18 + Vite SPA\n(localhost:5173)"] -->|REST JSON + Bearer JWT\n+ X-Organization-Id| API["FastAPI Modular Monolith\n(localhost:8001 -> :8000)"]
    TG["Telegram Webhook"] -->|X-Telegram-Bot-Api-Secret-Token| API
    API -->|nexa_app (NOBYPASSRLS)\nTransaction-scoped RLS| PG["PostgreSQL 16\n(localhost:5433 -> :5432)"]
    API -->|Optional HTTPS| OAI["OpenAI Chat Completions\n(or deterministic fallback)"]
    API -->|Optional HTTPS| TGAPI["Telegram Bot API\n(or offline recorded)"]
```

---

## 2. Layer Boundaries & Dependency Direction Assessment

| Layer | Directory | Observed Responsibility | Audit Verdict |
|---|---|---|---|
| **Presentation / API** | `backend/app/api/v1/` | FastAPI routers, Pydantic DTOs, RBAC dependency injection (`require_permission`) | **Good.** Route handlers delegate cleanly to `app/application/*`; no direct SQL inside routes. |
| **Application / Use Cases** | `backend/app/application/` | Orchestration, transaction boundaries, RLS binding, audit recording | **Mixed.** Clean service boundaries, but several services mix ORM queries with business-state checks without atomic SQL locks (`SELECT ... FOR UPDATE` or atomic `UPDATE ... WHERE version = ?`). |
| **Domain** | `backend/app/domain/` | Pure Python negotiation math, FSMs, provenance rules, lead scoring, autonomy gate | **Strong structure, critical math flaws.** Completely decoupled from SQLAlchemy/FastAPI (100% unit-testable), **but** `utility.py` and `zopa.py` use IEEE-754 `float` instead of `Decimal`, fail to reject `NaN`/`Inf`, and omit currency validation. |
| **Infrastructure** | `backend/app/infrastructure/` | SQLAlchemy ORM, Postgres session, AI provider/sanitizer, Telegram/stub adapters | **Partial.** Clean adapter abstractions, but `ai/provider.py` silently swallows all exceptions on line 254 without logging error details, and lacks a structured commercial offer extraction pipeline. |
| **Frontend** | `frontend/src/` | Feature-folder React SPA with TanStack Query + Zustand | **Functional UI, zero test harness.** Clean typing (`tsc --noEmit` passes), no fake metrics, but lacks automated UI/E2E/a11y verification and carries a HIGH severity `zod` vulnerability. |

---

## 3. Database & Tenancy Architecture Audit
- **Strengths:**
  - Dual-role PostgreSQL setup (`nexa_admin` runs Alembic DDL; `nexa_app` has `NOSUPERUSER NOBYPASSRLS`).
  - Fail-closed `FORCE ROW LEVEL SECURITY` on all tenant tables (`0001`–`0005`).
  - Transaction-scoped `set_config('app.current_org_id', ..., true)` bound after membership verification in `deps.py`.
  - Safe `SECURITY DEFINER` function `resolve_webhook_account(uuid, text)` prevents RLS weakening and account enumeration on server-to-server Telegram webhooks.
- **Confirmed Architectural Weaknesses:**
  1. **Non-atomic optimistic concurrency:** `negotiation_service.py` checks `session.version != expected_version` in Python memory before incrementing `session.version += 1` without `SELECT ... FOR UPDATE` or conditional SQL `WHERE version = :expected_version`. Under simultaneous requests, two transactions can read `version=1`, compute the same `next_round_num`, and both commit because `negotiation_rounds` lacks `UNIQUE (session_id, round_number)`.
  2. **Unlocked approval execution race:** `approval_service.py` checks `req.status != "PENDING"` without row-level locking (`FOR UPDATE`) and lacks an idempotency key or content hash check, risking duplicate message dispatch under concurrent clicks/retries.
  3. **Disconnection between Approval Center and Channel Adapters:** Approving `SEND_AI_REPLY` writes a `Message` row with `delivery_status="SENT"` directly to PostgreSQL instead of dispatching through `channel_service.send_channel_outbound_message()` for Telegram conversations.
  4. **Orphaned `background_jobs` table:** Created in `0001_initial_foundation_rls.py` with no worker/dispatcher consuming it, so external HTTP calls (OpenAI, Telegram) still execute synchronously inside FastAPI request threads.
  5. **FTS Language Mismatch:** `0004_ai_kb_approvals_rls.py` creates `GIN (to_tsvector('english', content))`, which does not match Arabic text normalization effectively.

---

## 4. Security Architecture Audit
- **Strengths:** Argon2id password hashing, Fernet encryption at rest for channel bot tokens, SHA-256 hashed webhook secrets, 6-role RBAC matrix with hierarchy enforcement, prompt-injection detection + XML boundary wrapping.
- **Confirmed Security Weaknesses:**
  1. **Stateless unrevoked refresh tokens & missing logout/reset:** `auth_service.py` issues JWT refresh tokens with no persistence/revocation table, no `POST /api/v1/auth/logout`, and no password reset flow.
  2. **No rate limiting or body-size limits:** `app/main.py` has zero brute-force throttling on `/auth/login`, `/auth/register`, or `/webhooks/telegram/*`, and no max payload size middleware.
  3. **Production secret startup guard missing:** `app/core/config.py` provides hardcoded dev defaults for `JWT_SECRET_KEY` and `CREDENTIALS_ENCRYPTION_KEY` without raising a startup error when `APP_ENV=production`.
  4. **Unchecked `edited_reply` on approval:** `approval_service.py` accepts `edited_reply` during `approve_request()` without re-validating org discount/restricted-commitment constraints or binding approval to a content digest.
  5. **Frontend dependency vulnerability:** `zod <4.6.6` HIGH severity DoS (`GHSA-mrhx-c7xc-m3w5`).

---

## 5. Observability & Reliability Architecture Audit
- Structured JSON logging with `X-Request-ID` middleware exists in `app/core/logging.py` and `app/main.py`.
- **Missing:** OpenTelemetry tracing SDK & exporter, Prometheus `/metrics`, Sentry/error-tracking integration, worker health monitoring, tested PostgreSQL backup/restore procedures, and chaos/failure-mode test coverage.
