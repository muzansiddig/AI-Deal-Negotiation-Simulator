# Database Integrity Report — Phase Two

## 1. Schema & Migration Status (`0001` – `0006`)
| Revision | Tables / Objects | Integrity Controls | Verification Status |
|---|---|---|---|
| `0001_initial_foundation_rls` | `users`, `organizations`, `organization_memberships`, `invitations`, `organization_policies`, `audit_logs`, `background_jobs` | PKs, FKs (`CASCADE`/`SET NULL`), unique slugs/emails/memberships, fail-closed `FORCE RLS` | Previously verified on Postgres 16; re-run **BLOCKED** (Docker offline) |
| `0002_core_business_platform_rls` | `customers`, `customer_identities`, `conversations`, `messages`, `conversation_events`, `leads` | Check constraints on enums, unique `external_message_id` per org/conv, `FORCE RLS` | Previously verified; re-run **BLOCKED** |
| `0003_negotiation_engine_rls` | `deals`, `deal_issues`, `negotiation_sessions`, `negotiation_rounds`, `negotiation_evaluations` | Check constraints on mode/state/BATNA/rounds, unique `session_id` on evaluations, `FORCE RLS` | Previously verified; re-run **BLOCKED** |
| `0004_ai_kb_approvals_rls` | `knowledge_documents`, `document_chunks`, `approval_requests`, `ai_usage_logs` | Unique `(document_id, version, chunk_index)`, GIN FTS index, `FORCE RLS` | Previously verified; re-run **BLOCKED** |
| `0005_channels_webhooks_rls` | `connected_accounts`, `webhook_events`, `resolve_webhook_account(uuid, text)` | Unique `(connected_account_id, external_event_id)`, `SECURITY DEFINER` scoped resolver, `FORCE RLS` | Previously verified; re-run **BLOCKED** |
| **`0006_phase2_concurrency_and_approval_integrity`** *(new)* | Alters `negotiation_rounds`, `approval_requests`, `document_chunks` | Adds `UNIQUE(session_id, round_number)`, `content_sha256`, partial unique `(organization_id, idempotency_key)`, and multilingual `'simple'` GIN FTS index | Code & lint verified (`ruff` PASS); **live Postgres upgrade/downgrade/upgrade BLOCKED until Docker Desktop starts** |

## 2. RLS & Role Enforcement
- Runtime connects as `nexa_app` (`NOSUPERUSER NOBYPASSRLS`); migrations execute as `nexa_admin`.
- Every service flushes & refreshes entities **before** `db.commit()` while transaction-scoped `app.current_org_id` is active.
- **Stop-Condition Honesty:** Migration `0006` must execute `alembic upgrade head && alembic downgrade -1 && alembic upgrade head` against live PostgreSQL 16 as soon as Docker Desktop is started before any Phase 2 release gate can be marked `PASS`.
