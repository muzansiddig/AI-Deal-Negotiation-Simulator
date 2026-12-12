# Requirements Traceability Matrix (RTM) — Phase One

| Req ID | Owning Code | Unit Tests | Property Tests | Integration / RLS Tests | E2E / Security / Perf Verification | Target Phase |
|---|---|---|---|---|---|---|
| **REQ-NEG-001** | `domain/negotiation/utility.py`, `application/negotiation_service.py` | `test_m3_negotiation_engine.py`, `test_phase2_financial_and_invariants.py` | Hypothesis hard-limit invariant (Phase 3) | `test_m3_negotiation_rls.py` | Playwright negotiation journey (Phase 3/8) | Phase 2 |
| **REQ-NEG-002** | `domain/negotiation/financial.py`, `utility.py`, `zopa.py` | `test_phase2_financial_and_invariants.py` | Hypothesis Decimal/currency/NaN invariants (Phase 3) | `test_m3_negotiation_rls.py` | Mutation test on `financial.py` & `utility.py` (Phase 3) | Phase 2 |
| **REQ-NEG-003** | `domain/negotiation/zopa.py` | `test_m3_negotiation_engine.py`, `test_phase2_financial_and_invariants.py` | Hypothesis ZOPA overlap invariant (Phase 3) | `test_m3_negotiation_rls.py` | UI `LIVE` vs `SIMULATION` separation check | Phase 2 |
| **REQ-NEG-004** | `domain/negotiation/state_machine.py`, `negotiation_service.py` | `test_m3_negotiation_engine.py`, `test_phase2_financial_and_invariants.py` | Hypothesis FSM transition invariant (Phase 3) | `test_m3_negotiation_rls.py` | Audit trail verification | Phase 2 |
| **REQ-NEG-005** | `application/negotiation_service.py`, migration `0006` | `test_phase2_financial_and_invariants.py` | N/A | `test_m3_negotiation_rls.py` (concurrent conflict + Alembic `0006`) | k6 concurrent session contention (Phase 6) | Phase 2 |
| **REQ-APP-001** | `application/approval_service.py`, migration `0006` | `test_phase2_financial_and_invariants.py`, `test_m4_ai_and_autonomy.py` | Hypothesis policy-gate invariant (Phase 3) | `test_m4_ai_kb_approvals_rls.py` | RBAC negative tests + duplicate click test | Phase 2 |
| **REQ-APP-002** | `application/approval_service.py`, `channel_service.py` | `test_m5_channels.py`, `test_phase2_financial_and_invariants.py` | N/A | `test_m5_channels_and_analytics_rls.py` | MockTransport live & offline dispatch tests | Phase 2 |
| **REQ-TEN-001** | `api/v1/deps.py`, migrations `0001`–`0006` | `test_domain_and_rbac.py` | N/A | All 5 `tests/integration/test_*_rls.py` | Raw `nexa_app` SQL RLS assertions | Verified / Ongoing |
| **REQ-AUTH-001** | `application/auth_service.py`, `core/config.py`, `main.py` | `test_domain_and_rbac.py` | N/A | `test_multitenancy_rls_rbac.py` | Phase 5 auth & brute-force tests | Phase 5 |
| **REQ-AI-001** | `infrastructure/ai/sanitizer.py`, `domain/policies/autonomy.py` | `test_m4_ai_and_autonomy.py` | Hypothesis sanitizer fuzzing (Phase 3) | `test_m4_ai_kb_approvals_rls.py` | Phase 4 prompt-injection red-team set | Verified / Phase 4 |
| **REQ-AI-002** | `infrastructure/ai/extractor.py` (planned Phase 4) | Planned Phase 4 | Planned Phase 4 | Planned Phase 4 | Curated benchmark evaluation harness (Phase 4) | Phase 4 |
| **REQ-CH-001** | `infrastructure/integrations/telegram.py`, `channel_service.py` | `test_m5_channels.py` | Hypothesis idempotency invariant (Phase 3) | `test_m5_channels_and_analytics_rls.py` | Forged secret & replay tests | Verified |
| **REQ-ANL-001** | `application/analytics_service.py` | N/A (SQL-only) | N/A | `test_m5_channels_and_analytics_rls.py` | Cross-tenant zero-leakage assertions | Verified |
| **REQ-SEC-001** | `frontend/package.json`, `backend/pyproject.toml`, `.github/workflows/ci.yml` | N/A | N/A | CI pipeline | `npm audit`, `pip-audit`, Gitleaks, Semgrep, Trivy | Phase 5 & Phase 9 |
