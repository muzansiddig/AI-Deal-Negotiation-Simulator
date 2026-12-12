# Product Requirements Document (PRD) — NexaNegotiation

## 1. Product Vision
**NexaNegotiation** is a Multi-Tenant AI Business Communication & Negotiation SaaS platform enabling organizations to unify customer messaging, manage CRM & lead qualification, run deterministic multi-issue commercial negotiations, govern AI assistance via strict backend policies, and measure outcomes from persisted data.

## 2. Core Modules & Scope Status

| Module | Implemented Capabilities | Status |
|---|---|---|
| **Multi-Tenant Foundation & Auth** | Organization signup, Argon2id password hashing, JWT access/refresh tokens, multi-org membership switcher, invitation acceptance, 6-role RBAC (`OWNER`, `ADMIN`, `MANAGER`, `SALES_AGENT`, `SUPPORT_AGENT`, `VIEWER`), audit logs, PostgreSQL 16 fail-closed RLS (`nexa_app` `NOBYPASSRLS`). | Verified |
| **CRM, Unified Inbox & Leads** | Customers with field-level provenance (`VERIFIED` protected from AI overwrite), multi-channel identities, 6-state validated conversation FSM, optimistic concurrency (`version` → `409`), idempotent message ingestion, internal notes, explainable deterministic 0–100 BANT lead scorer. | Verified |
| **Negotiation Intelligence Engine** | Multi-issue weighted utility ($U(x)=\sum w_i u_i(x_i)$ with 5 curve types), hard & org policy constraints, honest BATNA/ZOPA (`INSUFFICIENT_DATA` in `LIVE` mode when counterparty bounds unknown), 8-state FSM, 5 ranked strategies, independent `SIMULATION` opponent segregated from `LIVE`, deterministic 8-metric evaluator. | Verified |
| **AI Communication, KB & Approvals** | Versioned tenant Knowledge Base with PostgreSQL GIN Full-Text Search & soft-delete, English/Arabic + KB prompt-injection sanitizer, Pydantic structured AI output, OpenAI adapter + deterministic grounded fallback, 3 backend-enforced autonomy modes (`COPILOT`, `SUPERVISED_AUTONOMY`, `CONTROLLED_AUTONOMY`), Human Approval Center, `ai_usage_logs`. | Verified |
| **Social Channels & Analytics** | Provider-agnostic `ChannelAdapter`, full Telegram Bot API adapter (encrypted token at rest, `X-Telegram-Bot-Api-Secret-Token` verification via `SECURITY DEFINER` resolver, idempotent `webhook_events` deduplication, outbound sending, health check, disconnect), WhatsApp/Instagram adapter interfaces (explicitly documented as interface-only pending Meta credentials), real SQL-aggregated persisted analytics (`/api/v1/analytics/overview`). | Verified |

## 3. Non-Functional Requirements
- **Strict Tenant Isolation:** Every tenant table enforces PostgreSQL `FORCE ROW LEVEL SECURITY` using transaction-scoped `app.current_org_id`.
- **Financial & Policy Integrity:** LLMs never compute financial utilities, never alter constraints, and never bypass approval gates.
- **Zero Fabricated Metrics:** All analytics and evaluation figures come strictly from persisted PostgreSQL rows; missing data returns `null` / `N/A`.
