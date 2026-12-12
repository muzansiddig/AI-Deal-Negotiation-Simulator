# NexaNegotiation

[![CI](https://github.com/muzansiddig/AI-Deal-Negotiation-Simulator/actions/workflows/ci.yml/badge.svg)](https://github.com/muzansiddig/AI-Deal-Negotiation-Simulator/actions/workflows/ci.yml)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://www.python.org/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.7-3178C6.svg)](https://www.typescriptlang.org/)
[![PostgreSQL 16 RLS](https://img.shields.io/badge/PostgreSQL-16%20RLS-336791.svg)](https://www.postgresql.org/)

**NexaNegotiation** is a multi-tenant B2B procurement-negotiation assistant built for procurement managers and commercial buying teams who manage supplier offers across Arabic and English communication channels. It replaces error-prone spreadsheets and ad-hoc chat threads by reading supplier offers (Email, WhatsApp, Telegram, and PDF/XLSX/DOCX attachments), calculating negotiation boundaries and counteroffers in deterministic fixed-point `Decimal` code, proposing grounded replies, and enforcing company pricing, discount, and human-approval policies **in backend code—never by trusting an LLM**. Measured baseline guarantees: **0** hard-constraint bypasses across adversarial suites, **100%** fail-closed tenant isolation across all 23 PostgreSQL 16 Row-Level Security tables, **1.25s** verified backup/restore RTO, and **0** critical WCAG/axe violations across audited Arabic RTL routes.

> **Current Status:** Phases 0–5 are **Implemented & Verified** (**83/83** backend tests on live PostgreSQL 16 + Redis 7 with **94.08%** core/domain coverage, **5/5** Vitest unit tests, **2/2** live Playwright E2E + `@axe-core/playwright` RTL journeys, 5/5 Docker Compose services healthy). See [docs/DEMO.md](docs/DEMO.md), [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md), and [engineering-reports/FINAL_PRODUCTION_READINESS_REPORT.md](engineering-reports/FINAL_PRODUCTION_READINESS_REPORT.md) for exact verified capabilities and open release gates.

---

## Visual Walkthrough & 90-Second Demo

See [docs/DEMO.md](docs/DEMO.md) for the complete 90-second live Arabic procurement walkthrough (`python backend/scripts/seed_arabic_demo.py`).

| Arabic RTL Negotiation Workspace (Pareto, Concession Timeline, Utility Curves, ZOPA/BATNA) | Persisted Analytics & Governance KPIs (Arabic RTL) |
|---|---|
| ![Arabic RTL Negotiation Workspace](docs/assets/rtl-negotiation-workspace.png) | ![Arabic RTL Persisted Analytics](docs/assets/rtl-analytics.png) |

| Threaded Arabic Email Inbox & Blocked Injection |
|---|
| ![Arabic RTL Unified Inbox](docs/assets/rtl-inbox.png) |

---

## Core Architecture & Guardrails

- **The LLM Only Proposes; Deterministic Code Validates and Decides:** All prices, totals, taxes, discounts, multi-issue utilities, BATNA/ZOPA bounds, and state transitions run in pure fixed-point `Decimal` Python (`backend/app/domain/negotiation/`).
- **Strict Multi-Tenancy (Fail-Closed PostgreSQL 16 RLS):** Runtime queries execute under non-superuser `nexa_app` (`NOBYPASSRLS`) with `FORCE ROW LEVEL SECURITY` on all 23 tenant tables; migrations run separately under `nexa_admin`.
- **Policy-Enforced Human Approvals:** `COPILOT`, `SUPERVISED_AUTONOMY`, and `CONTROLLED_AUTONOMY` modes are enforced server-side with SHA-256 content-hash binding, `SELECT ... FOR UPDATE` row locking, and restricted-commitment re-validation.
- **Prompt-Injection Defense (Arabic + English):** Untrusted supplier messages and KB snippets are sanitized and isolated; injection attempts escalate directly to human review and are logged in `ai_usage_logs`.
- **Read-Only MCP & Simulation Hardening:** Exposes tenant-authenticated read-only MCP JSON-RPC tools (`evaluate_offer`, `compute_zopa`, `list_strategies`) under RBAC + RLS, `SIMULATION`-only persona opponents (`EASY`/`MEDIUM`/`HARD`) with post-session scorecards strictly segregated from `LIVE` deals, and OpenTelemetry spans + Prometheus `/metrics`.

## Stack
- **Backend:** Python 3.12+, FastAPI, SQLAlchemy 2.x, Alembic (`0001`–`0008`), Pydantic v2, Argon2id, PyJWT (with DB-backed refresh-token revocation), Fernet encryption, `pypdf`/`openpyxl`, OpenTelemetry API + Prometheus `/metrics`, PostgreSQL 16 (23 `FORCE RLS` tables), Redis 7
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS (logical RTL), `react-i18next` (EN/AR), Recharts, TanStack Query, Zustand, React Hook Form, Zod v4, Vitest, Playwright + `@axe-core/playwright`
- **Infrastructure & CI:** Docker Compose (5 services: `postgres`, `redis`, `backend`, `worker`, `frontend`), GitHub Actions CI (backend, frontend, Playwright/axe-core, Docker builds, Gitleaks, `pip-audit`, Semgrep, Trivy)

---

## Quick Start (Docker Compose)

```bash
cp .env.example .env
docker compose up -d --build
```

- **Frontend App:** `http://localhost:5173`
- **Backend Health:** `http://localhost:8001/api/v1/health`
- **Prometheus Metrics:** `http://localhost:8001/metrics`
- **Read-Only MCP Endpoint:** `POST http://localhost:8001/api/v1/mcp` (requires JWT + `X-Organization-Id`)
- **OpenAPI / Swagger:** `http://localhost:8001/api/v1/docs`

### Running Tests Locally
```bash
# Backend static lint + unit/property/AI/security/reliability tests
cd backend && ruff check app tests && pytest tests/unit -v

# Full live PostgreSQL 16 RLS integration suite (via Docker test image)
docker build --target test -t nexa-backend-test ./backend
docker run --rm --network ai-deal-negotiation-simulator-main_default \
  -e DATABASE_URL=postgresql+psycopg://nexa_app:nexa_app_dev_password@postgres:5432/nexanegotiation \
  -e MIGRATION_DATABASE_URL=postgresql+psycopg://nexa_admin:nexa_admin_dev_password@postgres:5432/nexanegotiation \
  nexa-backend-test sh -c "alembic upgrade head && ruff check app tests && pytest -v"

# Frontend unit tests, typecheck & build
cd frontend && npm test && npm run typecheck && npm run build
```

---

## Documentation & Engineering Evidence
- Architecture & Specs: [docs/SYSTEM_ARCHITECTURE.md](docs/SYSTEM_ARCHITECTURE.md), [docs/NEGOTIATION_ENGINE.md](docs/NEGOTIATION_ENGINE.md), [docs/SECURITY_MODEL.md](docs/SECURITY_MODEL.md), [docs/AI_DESIGN.md](docs/AI_DESIGN.md), [docs/ENVIRONMENT_VARIABLES.md](docs/ENVIRONMENT_VARIABLES.md)
- Audit & Verification Reports: [engineering-reports/FINAL_PRODUCTION_READINESS_REPORT.md](engineering-reports/FINAL_PRODUCTION_READINESS_REPORT.md)

## Legacy Prototype Archive
The earlier Node.js + SQLite + n8n prototype has been archived on branch [`archive/legacy-prototype`](https://github.com/muzansiddig/AI-Deal-Negotiation-Simulator/tree/archive/legacy-prototype).
