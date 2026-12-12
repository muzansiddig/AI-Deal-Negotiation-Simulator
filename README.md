# NexaNegotiation

[![CI](https://github.com/muzansiddig/AI-Deal-Negotiation-Simulator/actions/workflows/ci.yml/badge.svg)](https://github.com/muzansiddig/AI-Deal-Negotiation-Simulator/actions/workflows/ci.yml)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://www.python.org/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.7-3178C6.svg)](https://www.typescriptlang.org/)
[![PostgreSQL 16 RLS](https://img.shields.io/badge/PostgreSQL-16%20RLS-336791.svg)](https://www.postgresql.org/)

**NexaNegotiation** is a multi-tenant B2B procurement-negotiation assistant built for procurement managers and commercial buying teams who manage supplier offers across Arabic and English communication channels. It replaces error-prone spreadsheets and ad-hoc chat threads by reading supplier offers, calculating negotiation boundaries and counteroffers in deterministic fixed-point `Decimal` code, proposing grounded replies, and enforcing company pricing, discount, and human-approval policies **in backend code—never by trusting an LLM**. Measured baseline guarantees: **0** hard-constraint bypasses across adversarial suites, **100%** fail-closed tenant isolation across all 22 PostgreSQL 16 Row-Level Security tables, and **1.25s** verified backup/restore RTO.

> **Current Status:** Core Multi-Tenant Platform, Deterministic Multi-Issue Negotiation Engine, AI Governance & Approval Center, Telegram Integration, Persisted Analytics, and Security Hardening are **Implemented & Verified** (57/57 backend tests on live PostgreSQL 16 + 5/5 frontend tests). See [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md) and [engineering-reports/FINAL_PRODUCTION_READINESS_REPORT.md](engineering-reports/FINAL_PRODUCTION_READINESS_REPORT.md) for exact verified capabilities and open release gates.

---

## Visual Walkthrough *(Demo Media — Populated in Phase 4)*

| Unified Inbox & Arabic RTL | Negotiation Workspace (Pareto, ZOPA & Concession Timeline) |
|---|---|
| `<!-- TODO(Phase 4): docs/assets/demo-inbox-rtl.gif -->` | `<!-- TODO(Phase 4): docs/assets/demo-negotiation-workspace.png -->` |

---

## Core Architecture & Guardrails

- **The LLM Only Proposes; Deterministic Code Validates and Decides:** All prices, totals, taxes, discounts, multi-issue utilities, BATNA/ZOPA bounds, and state transitions run in pure fixed-point `Decimal` Python (`backend/app/domain/negotiation/`).
- **Strict Multi-Tenancy (Fail-Closed PostgreSQL 16 RLS):** Runtime queries execute under non-superuser `nexa_app` (`NOBYPASSRLS`) with `FORCE ROW LEVEL SECURITY` on all 22 tenant tables; migrations run separately under `nexa_admin`.
- **Policy-Enforced Human Approvals:** `COPILOT`, `SUPERVISED_AUTONOMY`, and `CONTROLLED_AUTONOMY` modes are enforced server-side with SHA-256 content-hash binding, `SELECT ... FOR UPDATE` row locking, and restricted-commitment re-validation.
- **Prompt-Injection Defense (Arabic + English):** Untrusted supplier messages and KB snippets are sanitized and isolated; injection attempts escalate directly to human review and are logged in `ai_usage_logs`.

## Stack
- **Backend:** Python 3.12+, FastAPI, SQLAlchemy 2.x, Alembic (`0001`–`0007`), Pydantic v2, Argon2id, PyJWT (with DB-backed refresh-token revocation), Fernet encryption, PostgreSQL 16
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, TanStack Query, Zustand, React Hook Form, Zod v4, Vitest
- **Infrastructure & CI:** Docker Compose, GitHub Actions CI

---

## Quick Start (Docker Compose)

```bash
cp .env.example .env
docker compose up -d --build
```

- **Frontend App:** `http://localhost:5173`
- **Backend Health:** `http://localhost:8001/api/v1/health`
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
