# Repository Inventory — Phase Zero Baseline Audit

- **Audit Date:** 2026-12-12
- **Workspace Root:** `c:\Users\muzan\Downloads\AI-Deal-Negotiation-Simulator-main`
- **Repository Nature:** Monorepo containing the primary **NexaNegotiation** Multi-Tenant SaaS platform (`backend/`, `frontend/`, `infra/`, `docs/`, `.github/`) alongside an archived Node.js + SQLite + n8n prototype (`legacy-prototype/`).

---

## 1. Top-Level Directory Map

| Directory / File | Purpose | Entry Point / Key Files | Status |
|---|---|---|---|
| `backend/` | Primary Python 3.12 + FastAPI + SQLAlchemy 2.x + Alembic modular monolith | `app/main.py`, `pyproject.toml`, `Dockerfile`, `alembic.ini` | Active |
| `frontend/` | Primary React 18 + TypeScript + Vite + Tailwind SPA | `src/main.tsx`, `src/App.tsx`, `package.json`, `Dockerfile` | Active |
| `infra/postgres/` | PostgreSQL role initialization for fail-closed RLS (`nexa_app` `NOBYPASSRLS`) | `init-roles.sql` | Active |
| `.github/workflows/` | GitHub Actions CI pipeline | `ci.yml` | Active (incomplete gates) |
| `docs/` | Engineering documentation & ADR | `SYSTEM_ARCHITECTURE.md`, `DATABASE_DESIGN.md`, `NEGOTIATION_ENGINE.md`, `SECURITY_MODEL.md`, `AI_DESIGN.md`, `API_SPECIFICATION.md`, `DEPLOYMENT_GUIDE.md`, `TESTING_STRATEGY.md`, `PRODUCT_REQUIREMENTS.md`, `ENVIRONMENT_VARIABLES.md`, `IMPLEMENTATION_STATUS.md`, `ARCHITECTURE_DECISIONS/001-modular-monolith-and-rls.md` | Present |
| `legacy-prototype/` | Archived Node.js v24 + SQLite deal simulator & 6 n8n JSON workflows | `server.js`, `package.json`, `src/*.js`, `tests/*.test.js`, `___*.json` | Preserved Legacy |
| Root configs | Compose orchestration & env template | `docker-compose.yml`, `.env.example`, `.gitignore`, `README.md` | Active |

---

## 2. Backend Module Inventory (`backend/`)

### Migrations (`backend/alembic/versions/`)
1. `0001_initial_foundation_rls.py` — `users`, `organizations`, `organization_memberships`, `invitations`, `organization_policies`, `audit_logs`, `background_jobs` + fail-closed RLS.
2. `0002_core_business_platform_rls.py` — `customers`, `customer_identities`, `conversations`, `messages`, `conversation_events`, `leads` + fail-closed RLS.
3. `0003_negotiation_engine_rls.py` — `deals`, `deal_issues`, `negotiation_sessions`, `negotiation_rounds`, `negotiation_evaluations` + fail-closed RLS.
4. `0004_ai_kb_approvals_rls.py` — `knowledge_documents`, `document_chunks` (GIN FTS), `approval_requests`, `ai_usage_logs` + fail-closed RLS.
5. `0005_channels_webhooks_rls.py` — `connected_accounts`, `webhook_events`, `resolve_webhook_account(uuid, text)` `SECURITY DEFINER` function + fail-closed RLS.

### Application Layers (`backend/app/`)
- **Core (`app/core/`):** `config.py`, `errors.py`, `logging.py`, `rbac.py`, `security.py` (5 files).
- **Domain (`app/domain/`):**
  - `conversations/state_machine.py`
  - `customers/provenance.py`
  - `leads/scoring.py`
  - `negotiation/{models,state_machine,utility,zopa,strategy,opponent,evaluator}.py` (7 files)
  - `policies/{models,autonomy}.py` (2 files)
- **Application Services (`app/application/`):** 13 service modules (`auth`, `organization`, `audit`, `customer`, `conversation`, `lead`, `deal`, `negotiation`, `knowledge`, `approval`, `ai_communication`, `channel`, `analytics`).
- **Infrastructure (`app/infrastructure/`):**
  - `db/{base,models,session}.py`
  - `ai/{provider,sanitizer,schemas}.py`
  - `integrations/{base,telegram,stubs,__init__}.py`
- **API v1 (`app/api/v1/`):** `router.py`, `deps.py`, `schemas.py`, `schemas_m2.py`, `schemas_m3.py`, plus 13 route modules (`auth`, `organizations`, `members`, `audit`, `customers`, `conversations`, `leads`, `deals`, `negotiations`, `knowledge`, `approvals`, `channels`, `analytics`).
- **Tests (`backend/tests/`):**
  - `unit/`: 5 files (18 unit tests)
  - `integration/`: 5 files (7 live PostgreSQL RLS integration tests)
  - `perf/`: `benchmark_api.py` (1 script)

---

## 3. Frontend Module Inventory (`frontend/src/`)
- **Core:** `main.tsx`, `App.tsx`, `index.css`, `vite-env.d.ts`
- **Shared Lib:** `lib/apiClient.ts`, `lib/authStore.ts`, `lib/types.ts`
- **Shared UI:** `components/AppLayout.tsx`, `components/ui.tsx`
- **Feature Pages (14 routes):** `auth/AuthPage.tsx`, `dashboard/DashboardPage.tsx`, `inbox/InboxPage.tsx`, `customers/CustomersPage.tsx`, `leads/LeadsPage.tsx`, `deals/DealsPage.tsx`, `negotiations/NegotiationWorkspacePage.tsx`, `approvals/ApprovalsPage.tsx`, `knowledge/KnowledgeBasePage.tsx`, `channels/ChannelsPage.tsx`, `analytics/AnalyticsPage.tsx`, `team/TeamPage.tsx`, `settings/PolicySettingsPage.tsx`, `audit/AuditLogsPage.tsx`.
- **Frontend Tests:** **NONE** (`0` unit, component, E2E, or accessibility test files).

---

## 4. Missing Capabilities Observed in Inventory
- No background worker / queue consumer process (despite `background_jobs` table existing in DB).
- No Redis cache or distributed rate limiter.
- No structured commercial offer extraction schema or curated AI evaluation benchmark dataset.
- No Python dependency lockfile (`uv.lock` / `poetry.lock` / pinned `requirements.lock`).
- No Vitest, Playwright, fast-check / Hypothesis, mutmut / Stryker, k6, Semgrep, Gitleaks, or Trivy configs.
- No OpenTelemetry SDK instrumentation, Prometheus exporter, Grafana dashboards, or Sentry wiring.
- Untracked build artifact directory present: `backend/nexanegotiation_backend.egg-info/`.
