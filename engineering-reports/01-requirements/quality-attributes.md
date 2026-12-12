# Quality Attributes Specification — Phase One

> Targets below are **engineering targets**, clearly distinguished from hard invariants and measured baseline values.

## 1. Hard Invariants (Zero Tolerance — Release Blockers)
- **Financial Calculation Accuracy:** 100% deterministic `Decimal` arithmetic; zero `NaN`/`Inf` constraint bypasses; zero silent currency mismatches.
- **Hard Constraint Enforcement:** 0% bypass rate across all unit, property, and integration tests.
- **Cross-Tenant Isolation:** 0 rows leaked across tenants at both API and PostgreSQL `nexa_app` RLS layers.
- **Unauthorized External Execution:** 0 unapproved external messages sent in `COPILOT` or `SUPERVISED_AUTONOMY` modes; 0 duplicate sends on duplicate approvals or replayed webhooks.
- **Secret Hygiene:** 0 plaintext credentials/tokens in API responses, logs, frontend bundles, or git history.

## 2. Service-Level Objectives (SLOs — Initial Engineering Targets)
- **Non-AI Synchronous API Latency (target workload):**
  - P50 < 100 ms *(baseline single-client measured: 6.5–24.4 ms)*
  - P95 < 300 ms *(baseline single-client measured: 7.5–39.6 ms)*
  - P99 < 800 ms *(baseline single-client measured: 7.8–101.3 ms)*
- **Application Error Rate (non-4xx business rejections):** < 0.5% under target load.
- **Recovery Objectives (to be verified in Phase 7 backup/restore drill):**
  - Target RTO: ≤ 15 minutes (single-host PostgreSQL restore + container restart).
  - Target RPO: ≤ 24 hours (daily automated `pg_dump`) / ≤ 5 minutes with WAL archiving.

## 3. Product & Code Quality Goals
- **Critical Domain Logic Coverage:** ≥ 95% statement coverage on `app/domain/negotiation/*`, `app/domain/policies/*`, `app/core/rbac.py`. *(Baseline: 85% aggregate across core/domain/AI/integrations; `zopa.py` at 43%, `utility.py` at 81%.)*
- **Mutation Testing:** Measure and document surviving mutants on financial & constraint logic (Phase 3).
- **Accessibility:** WCAG 2.2 AA compliance verified via axe-core + manual keyboard checks (Phase 8).
- **AI Extraction Quality (Phase 4 Experimental Targets — calibrated on real benchmark):**
  - Structured schema validity ≥ 99% after bounded validation/repair.
  - Critical commercial fields (unit price, quantity, currency) ≥ 95% field-level F1.
  - Zero unsupported financial claims in designated critical test set.
