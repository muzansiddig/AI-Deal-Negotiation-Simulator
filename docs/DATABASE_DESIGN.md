# Database Design — NexaNegotiation

## 1. Engine & Role Separation
- **Database:** PostgreSQL 16 (`postgres:16-alpine`).
- **Migration Role (`nexa_admin`):** Table owner; executes Alembic DDL migrations (`MIGRATION_DATABASE_URL`).
- **Runtime Role (`nexa_app`):** `NOSUPERUSER NOBYPASSRLS`; used by FastAPI (`DATABASE_URL`). Cannot bypass `FORCE ROW LEVEL SECURITY` policies.

## 2. Migration History (Alembic)
All migrations are verified with round-trip `upgrade head` → `downgrade -1` → `upgrade head`:
1. `0001_initial_foundation_rls`: `users`, `organizations`, `organization_memberships`, `invitations`, `organization_policies`, `audit_logs`, `background_jobs`.
2. `0002_core_business_platform_rls`: `customers`, `customer_identities`, `conversations`, `messages`, `conversation_events`, `leads`.
3. `0003_negotiation_engine_rls`: `deals`, `deal_issues`, `negotiation_sessions`, `negotiation_rounds`, `negotiation_evaluations`.
4. `0004_ai_kb_approvals_rls`: `knowledge_documents`, `document_chunks` (GIN FTS index), `approval_requests`, `ai_usage_logs`.
5. `0005_channels_webhooks_rls`: `connected_accounts`, `webhook_events` (unique per `(connected_account_id, external_event_id)`), and `SECURITY DEFINER` function `resolve_webhook_account(uuid, text)`.

## 3. Fail-Closed Row-Level Security Pattern
Every tenant-scoped table enables and forces RLS:
```sql
ALTER TABLE <table> ENABLE ROW LEVEL SECURITY;
ALTER TABLE <table> FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation_<table> ON <table>
USING (organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
WITH CHECK (organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid);
```
When `app.current_org_id` is unset or empty, `NULLIF(..., '')::uuid` evaluates to `NULL`, returning zero rows and blocking writes (**fail-closed**).

## 4. Concurrency & Idempotency Constraints
- **Optimistic Locking:** `conversations.version` and `negotiation_sessions.version` increment on state/round mutations; stale `expected_version` returns HTTP `409 Conflict`.
- **Idempotency:**
  - `messages`: deduplicated on `(organization_id, conversation_id, external_message_id)` when provided.
  - `webhook_events`: `UNIQUE (connected_account_id, external_event_id)` prevents replay/duplicate webhook ingestion.
- **Transaction Refresh Rule:** Services execute `db.flush()` and `db.refresh(entity)` **before** `db.commit()` because `set_config(..., true)` clears when the transaction commits.
