# Phase Six — Performance & Capacity Analysis Report

- **Audit Date:** 2026-12-12
- **Status:** Single-client PostgreSQL 16 baseline **MEASURED**; multi-VU `k6` load/stress/soak script **IMPLEMENTED** (`backend/tests/perf/k6_load_test.js`), live staging execution **NOT YET EXECUTED** (Docker offline).

## 1. Workload Model (Initial B2B SaaS Launch Profile)
- **Target Active Tenants:** 25 organizations; 50–150 concurrent active users at peak (distinct from total registered accounts).
- **Request Mix:** 60% reads (`GET /organizations/current`, `/conversations`, `/negotiations/sessions/{id}`, `/analytics/overview`), 25% writes (offers, messages, approvals), 10% inbound Telegram webhooks, 5% AI extraction/suggestion calls.

## 2. Actual Measured Single-Client PostgreSQL 16 Baseline (Milestone 5, 40 iterations/endpoint)
| Endpoint | Min (ms) | P50 (ms) | P95 (ms) | P99 (ms) | Target SLO | Status |
|---|---:|---:|---:|---:|---|---|
| `GET /api/v1/health` | 5.39 | **6.54** | **7.49** | **7.83** | P95 < 300ms | **PASS** |
| `GET /api/v1/organizations/current` (JWT + RLS) | 10.22 | **11.43** | **13.94** | **15.11** | P95 < 300ms | **PASS** |
| `POST /api/v1/webhooks/telegram/{id}` (Secret + RLS + Upsert) | 14.57 | **17.22** | **39.57** | **44.01** | P95 < 300ms | **PASS** |
| `GET /api/v1/analytics/overview` (Full RLS SQL Aggregation) | 21.55 | **24.40** | **33.11** | **101.27** | P95 < 300ms / P99 < 800ms | **PASS** |
| Deterministic Offer Extraction (`1,000` cases, CPU) | — | **0.14** | **0.28** | — | P95 < 50ms | **PASS** |

## 3. Remaining Performance Verification Before Production GO
- Execute `k6 run -e BASE_URL=http://localhost:8001 backend/tests/perf/k6_load_test.js` (normal, stress, spike, soak) against live Docker/staging with CPU, RAM, and PostgreSQL connection-pool telemetry.
- Capture `EXPLAIN ANALYZE` plans on `/analytics/overview` and `/knowledge/search` with ≥ 50,000 persisted rows across ≥ 10 tenants.
