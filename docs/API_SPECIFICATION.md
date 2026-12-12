# API Specification — NexaNegotiation (`/api/v1`)

Interactive OpenAPI/Swagger documentation is auto-generated at `/api/v1/docs` and `/api/v1/openapi.json` when the FastAPI server is running.

## Authentication & Tenant Context
- **Header:** `Authorization: Bearer <access_token>`
- **Tenant Switch Header:** `X-Organization-Id: <org_uuid>` (validated against `organization_memberships` before binding PostgreSQL RLS).
- **Error Envelope:** Standard JSON `{ "error": { "code": "...", "message": "...", "request_id": "..." } }`.

## Endpoint Groups

### 1. Authentication & Organizations
- `POST /api/v1/auth/register` — Register user + initial organization (`OWNER` role) + default policy.
- `POST /api/v1/auth/login` — Email/password login (Argon2id) → access & refresh JWTs.
- `POST /api/v1/auth/refresh` — Rotate access token via refresh token.
- `GET /api/v1/organizations/current` — Active org, role, resolved RBAC permissions, and policies.
- `PATCH /api/v1/organizations/current/policies` — Update autonomy mode, discount ceiling, escalation rules (`policy:update`).
- `GET/POST /api/v1/members`, `POST /api/v1/members/invitations`, `POST /api/v1/members/invitations/accept` — Team RBAC & invitation flow.
- `GET /api/v1/audit-logs` — Tenant-scoped audit trail (`audit:read`).

### 2. CRM, Unified Inbox & Leads
- `GET/POST /api/v1/customers`, `GET/PATCH /api/v1/customers/{id}` — Customer profiles with field provenance enforcement.
- `GET/POST /api/v1/conversations`, `GET /api/v1/conversations/{id}` — Paginated inbox & thread detail.
- `POST /api/v1/conversations/{id}/messages` — Add agent/customer/internal-note messages (idempotent `external_message_id`).
- `PATCH /api/v1/conversations/{id}/status` — Validated FSM transition with optimistic `expected_version`.
- `POST /api/v1/conversations/{id}/ai-suggest` — Grounded AI reply generation with prompt-injection scan & autonomy gate.
- `GET/POST/PATCH /api/v1/leads` — Deterministic 0–100 explainable BANT lead scoring.

### 3. Multi-Issue Negotiation Engine
- `GET/POST /api/v1/deals`, `GET /api/v1/deals/{id}` — Commercial deals with weighted multi-issue specs.
- `POST /api/v1/negotiations/sessions`, `GET /api/v1/negotiations/sessions/{id}` — Start `LIVE` or `SIMULATION` session and fetch full workspace (rounds, honest ZOPA, 5 ranked strategies, evaluation).
- `POST /api/v1/negotiations/sessions/{id}/offers` — Submit counterparty or our offer (optimistic locking + utility & constraint evaluation).
- `POST /api/v1/negotiations/sessions/{id}/simulate-step` — Advance `SIMULATION` opponent by one round (rejected in `LIVE` mode).
- `POST /api/v1/negotiations/sessions/{id}/accept|reject|evaluate` — Close session and persist deterministic 8-metric evaluation.

### 4. Knowledge Base & Approval Center
- `GET/POST /api/v1/knowledge/documents`, `PATCH/DELETE /api/v1/knowledge/documents/{id}` — Versioned KB docs with soft-delete.
- `GET /api/v1/knowledge/search?q=...` — PostgreSQL FTS chunk search with rankings and citations.
- `GET /api/v1/approvals`, `POST /api/v1/approvals/{id}/decide` — Review and approve/reject pending AI drafts (`approval:decide`).

### 5. Social Channels, Webhooks & Persisted Analytics
- `GET /api/v1/channels/capabilities` — Honest capability matrix for `TELEGRAM`, `WHATSAPP`, `INSTAGRAM`.
- `GET/POST /api/v1/channels/accounts` — List or connect channel account (returns `webhook_secret_once` exactly once).
- `POST /api/v1/channels/accounts/{id}/health` — Local config verification or optional `live_probe=true` Telegram `getMe`.
- `POST /api/v1/channels/accounts/{id}/disconnect` — Disable connected channel account.
- `POST /api/v1/channels/accounts/{id}/send` — Send outbound reply linked to a customer's channel identity.
- `POST /api/v1/webhooks/telegram/{account_id}` — Unauthenticated server-to-server Telegram webhook gated by `X-Telegram-Bot-Api-Secret-Token` + `resolve_webhook_account` + idempotent `webhook_events`.
- `GET /api/v1/analytics/overview?days=30&provider=...` — Persisted tenant metrics across Communication, CRM/Leads, Negotiations (Live vs Sim), AI Telemetry, Approvals, and Channels.
