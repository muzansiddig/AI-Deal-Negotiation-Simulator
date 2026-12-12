# Failure & Recovery Simulation Report — NexaNegotiation

Every failure scenario below was executed live against the running Docker stack (`nexa-backend`, `nexa-frontend`, `nexa-postgres`, `nexa-redis`) or verified via isolated failure tests.

| Scenario | Simulated Condition | Observed Behavior | Data / State Impact | Status |
|---|---|---|---|---|
| **Tampered JWT Token** | `GET /api/v1/auth/me` with forged Bearer token on live `nexa-backend` | Rejected with `HTTP 401 UNAUTHORIZED` | No session or data leaked | **PASS** |
| **Revoked Refresh Token Replay** | Sign Out -> `POST /api/v1/auth/logout` (`200`) -> replay `POST /api/v1/auth/refresh` | Replay rejected with `HTTP 401` | Refresh token permanently revoked in PostgreSQL | **PASS** *(after `DEF-001` fix)* |
| **Oversized Request Payload** | `POST /api/v1/auth/login` with `Content-Length: 99999999` on live `nexa-backend` | Rejected early by middleware with `HTTP 413 Payload Too Large` | Zero memory spike / DB writes | **PASS** |
| **Redis Burst Rate Limiting** | Rapid burst of `POST /api/v1/auth/login` requests against live `nexa-backend` (`rate_limiter: "redis"`) | Triggered `HTTP 429 RATE_LIMIT_EXCEEDED` on request #21 with `Retry-After: 59` header and incremented Prometheus `nexa_rate_limit_rejections_total` | Sliding window enforced cleanly | **PASS** |
| **Forged Webhook Signature** | WhatsApp webhook with invalid `X-Hub-Signature-256` HMAC | Rejected with `HTTP 401` | `0` webhook events or messages persisted | **PASS** |
| **Backend Unreachable (Browser)** | Live browser login attempt while `localhost:8001` refused connection (`ERR_CONNECTION_REFUSED`) | UI caught error cleanly and rendered `[role="alert"]: "Failed to fetch"` with zero uncaught crash; recovered immediately once backend returned | No false success or corrupt local state | **PASS** |
| **Nonexistent Deep Link (404)** | Direct navigation to `/negotiations/00000000-0000-0000-0000-000000000000` | Initially stuck on loading (**DEF-005**); post-fix renders immediate `[role="alert"]: "Negotiation session not found."` + `"Back to Deals Pipeline"` recovery link | Clean recovery path | **PASS** *(after `DEF-005` fix)* |
| **Unknown Frontend Route** | Direct navigation to `/unknown-qa-route` | Redirected safely to `/` | Zero blank screen or console error | **PASS** |
| **AI Provider Timeout / Failure** | Verified via unit/offline fallback suite (`test_phase1_hybrid_llm.py`) | Bounded exponential backoff retry (`retry_policy.py`) then automatic deterministic fallback | Zero request crashes; logged in `ai_usage_logs` | **PASS** |
| **Outbox Worker Transient Error** | Verified via `test_phase7_reliability_outbox.py` + live `nexa-worker` | Transient errors requeued with jitter; permanent/exhausted errors transitioned to `DEAD_LETTER` | Zero duplicate external sends | **PASS** |

## Honest Note on Untested Production Chaos Scenarios
- Live mid-transaction PostgreSQL primary failover and multi-node Redis cluster split-brain have **not** been executed in this local single-node Docker environment and remain part of the cloud staging chaos checklist.
