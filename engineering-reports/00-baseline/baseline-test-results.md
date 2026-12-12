# Baseline Test & Verification Results — Phase Zero

- **Execution Date:** 2026-12-12
- **Host Environment:** Windows (PowerShell 5.1), Python `3.12.10`, Node.js `v24.20.0`, npm `11.19.0`
- **Docker Engine Status during Baseline Run:** Stopped (`//./pipe/dockerDesktopLinuxEngine` unavailable)

> Every entry below reflects an actual command executed during Phase Zero on 2026-12-12. No result was inferred or assumed.

---

## 1. Execution Summary Matrix

| # | Check | Exact Command | Exit Code | Classification | Notes / Evidence |
|---|---|---|---|---|---|
| 1 | Frontend TypeScript Check | `npm.cmd --prefix frontend run typecheck` | `0` | **PASS** | `tsc --noEmit` completed with 0 errors. |
| 2 | Frontend Production Build | `npm.cmd --prefix frontend run build` | `0` | **PASS** | `vite build` succeeded in `5.12s` (`dist/assets/index-wvipYXX5.js` 434.95 kB, 1,671 modules). |
| 3 | Frontend Dependency Audit | `npm.cmd --prefix frontend audit` | `1` | **FAIL** | **1 HIGH severity vulnerability:** `zod <4.6.6` (`GHSA-mrhx-c7xc-m3w5`, memory exhaustion DoS). |
| 4 | Backend Static Lint (`ruff`) | `backend\.venv\Scripts\ruff.exe check backend/app backend/tests` | `0` | **PASS** | `All checks passed!` (0 warnings/errors). |
| 5 | Backend Unit Tests (Host `.venv`) | `backend\.venv\Scripts\pytest.exe backend/tests/unit -v` | `0` | **PASS** | **18 passed in 4.29s** (0 failed, 0 skipped). |
| 6 | Backend Unit Coverage (Domain/Core/AI/Integrations) | `backend\.venv\Scripts\pytest.exe backend/tests/unit -q --cov=app.domain --cov=app.core --cov=app.infrastructure.ai --cov=app.infrastructure.integrations --cov-report=term-missing` | `0` | **PASS** | **85% aggregate** across 1,093 statements (gaps: `zopa.py` 43%, `provider.py` 55%, `telegram.py` 79%, `autonomy.py` 80%, `utility.py` 81%). |
| 7 | Backend Unit Tests (Global System Python) | `python -m pytest backend/tests/unit -v` | `1` | **FAIL** | Global Python lacks project dependencies (`ModuleNotFoundError: No module named 'jwt'`); must use `backend\.venv` or Docker. |
| 8 | Docker Daemon Availability | `docker info --format "{{.ServerVersion}}"` | `1` | **BLOCKED** | Docker Desktop daemon not running (`open //./pipe/dockerDesktopLinuxEngine: The system cannot find the file specified`). |
| 9 | Backend PostgreSQL 16 Integration & RLS Tests | `pytest backend/tests/integration -v` (requires Postgres 16 + Docker) | N/A | **BLOCKED** | Blocked in this baseline run because Docker Desktop (hosting `nexa-postgres` & `nexa-backend-test`) is stopped. Previously passed 25/25 in Milestone 5, but classified **BLOCKED** for current Phase Zero baseline until re-executed. |
| 10 | Alembic Migration Validation (`0001`–`0005`) | `alembic upgrade head && alembic downgrade -1 && alembic upgrade head` | N/A | **BLOCKED** | Blocked pending Docker Desktop / PostgreSQL 16 availability. |
| 11 | Legacy Prototype Test Suite | `npm.cmd --prefix legacy-prototype test` | `0` | **PASS** | **23/23 passed** in `596.49ms` (0 failed). |
| 12 | Frontend Unit / Component Tests (Vitest) | N/A | N/A | **NOT IMPLEMENTED** | No test runner or frontend test files exist. |
| 13 | End-to-End Browser Tests (Playwright) | N/A | N/A | **NOT IMPLEMENTED** | No Playwright configuration or E2E browser journeys exist. |
| 14 | Property-Based Tests (Hypothesis / fast-check) | N/A | N/A | **NOT IMPLEMENTED** | No property-based invariant tests exist. |
| 15 | Mutation Testing (mutmut / Stryker) | N/A | N/A | **NOT IMPLEMENTED** | No mutation testing configured. |
| 16 | Security Scanners (Semgrep / Gitleaks / Trivy / ZAP) | N/A | N/A | **NOT IMPLEMENTED** | Not installed or configured in CI. |
| 17 | AI Curated Evaluation Benchmark (1,000 cases) | N/A | N/A | **NOT IMPLEMENTED** | No curated dev/val/test negotiation extraction benchmark exists. |
| 18 | Load / Stress / Soak Tests (k6) | N/A | N/A | **NOT IMPLEMENTED** | Only a 40-iteration single-client Python `TestClient` latency script (`tests/perf/benchmark_api.py`) exists; no multi-VU k6 stress/soak suite. |
| 19 | Backup / Restore & Chaos Reliability Tests | N/A | N/A | **NOT IMPLEMENTED** | No automated backup/restore drill or failure-injection tests exist. |

---

## 2. Detailed Baseline Unit Coverage Breakdown (Measured 2026-12-12)

| Module | Statements | Missed | Coverage | Notable Uncovered Paths |
|---|---:|---:|---:|---|
| `app/domain/negotiation/models.py` | 120 | 0 | **100%** | — |
| `app/domain/negotiation/state_machine.py` | 12 | 0 | **100%** | — |
| `app/infrastructure/ai/schemas.py` | 21 | 0 | **100%** | — |
| `app/domain/negotiation/opponent.py` | 51 | 1 | **98%** | Line 97 |
| `app/domain/conversations/state_machine.py` | 34 | 1 | **97%** | Line 91 |
| `app/infrastructure/ai/sanitizer.py` | 35 | 1 | **97%** | Line 44 |
| `app/core/rbac.py` | 41 | 2 | **95%** | Invalid role error path |
| `app/domain/negotiation/evaluator.py` | 34 | 2 | **94%** | Lines 49–50 |
| `app/domain/leads/scoring.py` | 55 | 6 | **89%** | Boundary scoring branches |
| `app/domain/customers/provenance.py` | 42 | 5 | **88%** | Error/edge branches |
| `app/domain/negotiation/strategy.py` | 37 | 5 | **86%** | Lines 21, 31–35 |
| `app/core/security.py` | 55 | 10 | **82%** | Refresh token creation & JWT error paths |
| `app/domain/negotiation/utility.py` | 113 | 22 | **81%** | Missing-issue, non-numeric, piecewise edge cases, hard_max |
| `app/domain/policies/autonomy.py` | 35 | 7 | **80%** | Several policy escalation branches |
| `app/infrastructure/integrations/telegram.py` | 104 | 22 | **79%** | Offline send, HTTP error mapping, retry exhaustion |
| `app/infrastructure/ai/provider.py` | 108 | 49 | **55%** | Live OpenAI HTTP call, JSON repair/fallback, Arabic branches |
| `app/domain/negotiation/zopa.py` | 37 | 21 | **43%** | Multi-issue ZOPA overlap/conflict paths |
| **TOTAL (Unit-Tested Core/Domain/AI/Integrations)** | **1,093** | **168** | **85%** | Application services (`app/application/*`) & API routes (`app/api/v1/*`) have **0% unit coverage** (tested only via blocked integration suite). |
