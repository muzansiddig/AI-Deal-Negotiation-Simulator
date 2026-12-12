# Testing Strategy & Verification — NexaNegotiation

## 1. Test Pyramid
1. **Pure Domain Unit Tests (`backend/tests/unit/`):**
   - RBAC matrix & role hierarchy (`test_domain_and_rbac.py`)
   - Policy validation, Argon2, JWT, Fernet crypto (`test_domain_and_rbac.py`)
   - Conversation FSM, Customer provenance protection, Deterministic BANT lead scoring (`test_m2_domain.py`)
   - Multi-issue utility curves (all 5), honest ZOPA (`LIVE` vs `SIMULATION`), 8-state FSM, strategy generator, opponent simulator, 8-metric evaluator (`test_m3_negotiation_engine.py`)
   - Prompt-injection sanitizer (English/Arabic/KB), 3 autonomy modes, hard discount block, KB chunking (`test_m4_ai_and_autonomy.py`)
   - Telegram bot token validation, secret-header verification, Telegram Update normalization, retry/error handling with mock `httpx.MockTransport`, WhatsApp/Instagram honest stub assertions (`test_m5_channels.py`)
2. **Live PostgreSQL 16 Integration, RLS & Adversarial Tests (`backend/tests/integration/`):**
   - Cross-tenant API & raw SQL `nexa_app` RLS isolation (`test_multitenancy_rls_rbac.py`)
   - Inbox FSM concurrency (`409`), idempotent messages, leads RLS (`test_m2_core_business_rls.py`)
   - Multi-issue deals, `LIVE` vs `SIMULATION` segregation, concurrent offer conflict (`409`), evaluation RLS (`test_m3_negotiation_rls.py`)
   - KB RLS + FTS + soft delete, prompt-injection escalation, autonomy modes, Approval Center RBAC (`test_m4_ai_kb_approvals_rls.py`)
   - Telegram account connection (secret returned once, token encrypted at rest), invalid/missing webhook secret (`401`), disconnected account webhook rejection (`401`), valid webhook auto-creating customer/conversation/message under RLS, duplicate `update_id` replay idempotency, cross-tenant channel isolation, outbound send, and persisted analytics accuracy (`test_m5_channels_and_analytics_rls.py`)
3. **Migration Round-Trip Verification:**
   - Every Alembic revision is verified with `alembic upgrade head && alembic downgrade -1 && alembic upgrade head`.
4. **Static Analysis & Frontend Build:**
   - Backend: `ruff check app tests`
   - Frontend: `tsc --noEmit && vite build`
5. **Performance & Load Verification (`backend/tests/perf/benchmark_api.py`):**
   - Measures real P50 / P95 / P99 response latencies across authenticated tenant requests, webhook ingestion, and analytics queries against live PostgreSQL 16 (never estimated).

## 2. Running All Tests via Docker
```bash
docker compose up -d postgres
docker build --target test -t nexa-backend-test ./backend
docker run --rm --network ai-deal-negotiation-simulator-main_default \
  -e DATABASE_URL=postgresql+psycopg://nexa_app:nexa_app_dev_password@postgres:5432/nexanegotiation \
  -e MIGRATION_DATABASE_URL=postgresql+psycopg://nexa_admin:nexa_admin_dev_password@postgres:5432/nexanegotiation \
  nexa-backend-test sh -c "alembic upgrade head && ruff check app tests && pytest -v"
```
