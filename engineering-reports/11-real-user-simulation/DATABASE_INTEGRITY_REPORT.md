# Database Integrity & Transaction Consistency Report — NexaNegotiation

- **Database Verified:** Live PostgreSQL 16 (`nexa-postgres:5432`), Alembic head `0008_phase3_channels_attach`.
- **Runtime Isolation Role:** Non-superuser `nexa_app` (`NOBYPASSRLS`) enforced on all API & worker queries.

## 1. Direct PostgreSQL Catalog & Integrity Assertions

| Check | Independent SQL / Verification Result | Status |
|---|---|---|
| Tenant Table `FORCE ROW LEVEL SECURITY` Coverage | `pg_class` query confirmed **23 / 23** tenant tables have `relrowsecurity = true` AND `relforcerowsecurity = true` | **PASS** |
| SQL Injection Survival (`'; DROP TABLE customers; --`) | Parameterized SQLAlchemy insert persisted literal display name; `customers` table intact (`260` rows) | **PASS** |
| Cross-Tenant RLS Isolation (6 API + MCP Probes) | Org B probing Org A customers, deals, negotiations, scorecards, and MCP received **6/6 HTTP 404** (`0` leaked rows) | **PASS** |
| Optimistic Concurrency Race (8 Concurrent Offer Threads) | `SELECT ... FOR UPDATE` + `expected_version` produced strictly **1× HTTP 201**, **7× HTTP 409**, and strictly **1** `negotiation_rounds` row in DB | **PASS** |
| Concurrent Approval Race (5 Concurrent Approve Threads) | Row-locked `approval_requests` produced strictly **1× HTTP 200**, **4× rejected (409/422)**, and single persisted decision | **PASS** |
| Webhook Idempotency (5× Identical Signed WhatsApp Replay) | All `5` returned HTTP `200`; DB query confirmed strictly **1** `messages` row for `external_message_id` | **PASS** |
| Credential Encryption at Rest | Direct inspection of `connected_accounts.credentials_encrypted` confirmed `312`-byte Fernet ciphertext with zero plaintext secret/token leakage | **PASS** |
| Soft-Delete Integrity (`knowledge_documents`) | `DELETE` set `is_deleted = true`; repeat `DELETE` returned `404`; Postgres FTS search returned `0` hits | **PASS** |
| Invalid Round Guard (`round_number < 1`) | `SELECT COUNT(*) FROM negotiation_rounds WHERE round_number < 1` = `0` | **PASS** |
| Refresh Token Revocation (`refresh_tokens`) | `POST /api/v1/auth/logout` revoked token in DB; subsequent `/api/v1/auth/refresh` returned HTTP `401` | **PASS** |
| Rollback on Validation/Overflow Error | After fixing `DEF-002`, invalid lead values fail before DB flush with zero orphan rows created | **PASS** |
