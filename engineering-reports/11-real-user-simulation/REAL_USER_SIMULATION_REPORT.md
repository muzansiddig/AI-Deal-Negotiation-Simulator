# Real-World User Simulation Report — NexaNegotiation

- **Execution Date:** 2026-12-12 / 2026-12-13
- **Environment Tested:** Live 5-Service Docker Compose Stack (`nexa-frontend` Vite/React on `:5173`, `nexa-backend` FastAPI on `:8001`, `nexa-postgres` PostgreSQL 16 with `FORCE RLS` on `:5433`, `nexa-redis` Redis 7 on `:6380`, `nexa-worker` standalone outbox processor)
- **Scope Executed:** 6 User Personas (A–F), 14 Frontend Routes, 55 OpenAPI Paths / 67 REST Operations + `/metrics`, **363** automated API/DB simulation calls (**53/53** transaction groups PASS after defect fixes), **85/85** backend pytest regression tests (`94.08%` core/domain coverage), **5/5** frontend Vitest tests, **27** live browser UI interaction checks across Desktop (`1280×800`), Tablet (`768×1024`), and Mobile (`390×844`) viewports in English LTR and Arabic RTL.

---

## 1. Complete Application Inventory Discovered

| Module | Routes / Endpoints | Core Transactions |
|---|---|---|
| Authentication & Sessions | `/auth`, `/api/v1/auth/{register,login,refresh,logout,me}` | Register org+owner, Login, JWT refresh, DB-backed refresh-token revocation |
| Multi-Tenant Org & Team | `/team`, `/settings`, `/api/v1/organizations/current*`, `/api/v1/members*` | Update org, update policies, invite member, accept invitation, RBAC role management, FREE_TRIAL 3-member cap |
| Customers CRM | `/customers`, `/api/v1/customers*` | Bilingual create/update/search, paginated listing, identity linking, attribute provenance protection |
| Unified Inbox & AI | `/inbox`, `/api/v1/conversations*` | Create thread, post messages/internal notes, 6-state FSM transitions with optimistic concurrency (`expected_version`), AI suggestion + Arabic/English prompt-injection escalation, commercial extraction, PDF/XLSX/DOCX attachment ingestion |
| Leads Pipeline | `/leads`, `/api/v1/leads*` | Create/update leads, deterministic 0–100 explainable scoring, decimal bounds enforcement |
| Deals & Negotiation Engine | `/deals`, `/negotiations/:sessionId`, `/api/v1/deals*`, `/api/v1/negotiations*`, `/api/v1/mcp` | Multi-issue weighted deals, LIVE vs SIMULATION sessions, fixed-point `Decimal` utility & hard-bound enforcement, 8-state FSM, `EASY`/`MEDIUM`/`HARD` simulation personas + `/scorecard`, read-only tenant-auth MCP JSON-RPC |
| Approvals & Knowledge Base | `/approvals`, `/knowledge`, `/api/v1/approvals*`, `/api/v1/knowledge*` | SHA-256 tamper-evident approve/reject with row locks, KB document versioning, Postgres FTS search, soft delete |
| Social Channels & Webhooks | `/channels`, `/api/v1/channels*`, `/api/v1/webhooks/{telegram,whatsapp,email}/*` | Fernet encrypted credentials, HMAC-SHA256 webhook verification, duplicate `external_message_id` idempotency, outbox worker |
| Analytics, Audit & Metrics | `/analytics`, `/audit`, `/api/v1/analytics/overview`, `/api/v1/audit/logs`, `/metrics` | Persisted SQL-backed KPIs, append-only tenant-scoped audit trail, Prometheus text exposition |

---

## 2. Persona Simulation Results

| Persona | Role / Profile | Workflows Executed | Result |
|---|---|---|---|
| **Persona A — First-Time User** | New Org Owner | Invalid registration -> Zod/422 recovery -> duplicate email 409 -> wrong password 401 -> valid login -> mixed AR/EN customer -> invalid deal weights 422 -> valid multi-issue deal -> hard-max offer rejection 422 -> feasible `EASY` simulation turn + scorecard | **PASS** (10/10) |
| **Persona B — Normal Daily User** | `SALES_AGENT` | 25 bilingual customers + Arabic (`الخليج`) & English (`Alpha`) search -> `VERIFIED` attribute provenance guard against `AI_INFERRED` overwrite -> conversation FSM (`OPEN -> WAITING_FOR_HUMAN -> RESOLVED -> CLOSED`) + illegal `CLOSED -> WAITING_FOR_CUSTOMER` blocked (`422`) -> lead creation & scoring -> live browser CRUD + F5 reload persistence | **PASS** (100%) |
| **Persona C — Advanced Power User** | `MANAGER` / Owner | Read-only MCP `evaluate_offer` + mutating `delete_deal` blocked (`-32601`) -> KB v1 -> v2 -> FTS search -> soft-delete -> repeat delete (`404`) -> 4 Recharts negotiation charts + accessible tables -> audit log filtering | **PASS** (100%) |
| **Persona D — Careless User** | Mistake / Concurrency / Bad Input | Stale conversation version (`409`) -> 8-thread concurrent offer race (`1×201, 7×409`, 1 DB round) -> 5-thread concurrent approval race (`1×200, 4×409`) -> 5× duplicate WhatsApp webhook replay (1 DB message) -> 20 boundary input cases -> Auth tab switch & nonexistent `/negotiations/0000...` 404 recovery | **PASS** (after fixing `DEF-002`, `DEF-003`, `DEF-004`, `DEF-005`) |
| **Persona E — Business Power User** | `ADMIN` / Owner | Connect WhatsApp (Fernet ciphertext verified in DB) -> forged HMAC rejected (`401`) -> Arabic 60% discount prompt-injection escalated to `PENDING_APPROVAL` -> LIVE negotiation completion (`deal.status = WON`, post-accept reject `422`) -> Analytics overview verified 100% identical to direct PostgreSQL `COUNT(*)` SQL | **PASS** (100%) |
| **Persona F — Administrator & Rival Tenant** | `OWNER`, `VIEWER`, Org B | Invite `SALES_AGENT` & `VIEWER`, FREE_TRIAL 4th-member cap (`422`), `VIEWER` write denial (`403` across 4 endpoints), Org B cross-tenant RLS denial (`404` across 6 endpoints including MCP), Sign Out revoking refresh token in DB (`POST /api/v1/auth/logout` `200`, replay `/auth/refresh` `401`) | **PASS** (after fixing `DEF-001`) |

---

## 3. Defects Discovered & Remediated During Simulation

During this simulation, **8 genuine defects** (`DEF-001` through `DEF-008`) were discovered by live user and API probing — **7 were fixed, regression-tested, and re-verified PASS**, and **1 low-severity partial Arabic i18n coverage item (`DEF-007`)** is logged transparently in [DEFECT_REGISTER.md](DEFECT_REGISTER.md).
