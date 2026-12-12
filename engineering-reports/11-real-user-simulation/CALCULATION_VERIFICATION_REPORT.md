# Mathematical & Business Calculation Verification Report — NexaNegotiation

Every business calculation was cross-checked against an **independent fixed-point `Decimal` oracle** and **independent PostgreSQL SQL aggregations** rather than trusting UI display values.

## 1. Independent Multi-Issue Utility & Policy Constraint Verification (250 Live API Calls)
- **Deal Configuration:** `BUYER`, currency `SAR`, org default `max_discount_pct = 10%`
  - `unit_price`: `LOWER_IS_BETTER`, `weight = 0.70`, `target = 3000`, `reservation = 3600`, `hard_min = 2400`, `hard_max = 3600` (org policy ceiling = `3000 × 1.10 = 3300`)
  - `delivery_days`: `LOWER_IS_BETTER`, `weight = 0.30`, `target = 7`, `reservation = 21`, `hard_min = 3`, `hard_max = 21`
- **Grid Swept:** 25 price points (`2400` to `3720` step `55`) × 10 delivery points (`3` to `21` step `2`) = **250 live MCP `evaluate_offer` calls**.
- **Oracle Formula:**
  $$U(x) = 0.70 \cdot u_{\text{price}}(x_p) + 0.30 \cdot u_{\text{delivery}}(x_d)$$
  with `is_feasible = (2400 <= x_p <= 3600) AND (3 <= x_d <= 21) AND ((x_p - 3000)/3000 * 100 <= 10%)`.
- **Measured Result:** **250 / 250 exact matches** (`0` mismatches within `<= 0.0002` tolerance; `100%` hard-bound & policy-ceiling parity).

## 2. Persisted Analytics vs Direct PostgreSQL SQL Parity
Executed against the QA organization created during Persona A–E workflows (`GET /api/v1/analytics/overview` vs direct `psycopg` SQL `COUNT(*)`):

| Metric | Direct PostgreSQL SQL | API Response (`/analytics/overview`) | Parity |
|---|---|---|---|
| Total Conversations | `2` | `2` | **EXACT MATCH** |
| Total Customers | `27` | `27` | **EXACT MATCH** |
| Total Leads | `1` | `1` | **EXACT MATCH** |
| Total Deals | `1` | `1` | **EXACT MATCH** |
| Total Negotiation Rounds | `5` | `5` | **EXACT MATCH** |
| Total Approval Requests | `1` | `1` | **EXACT MATCH** |
| `avg_savings_pct_vs_opening` (LIVE BUYER opening `3300` -> final `2970`) | `(3300 - 2970) / 3300 × 100 = 10.0%` | `10.0%` | **EXACT MATCH** |

## 3. Property-Based Financial & Domain Invariants (Regression Suite)
Re-verified during final regression run (`pytest -v`, **85/85 PASS**):
- `test_property_offer_exceeding_hard_max_is_never_feasible_150_cases` — **PASS**
- `test_property_offer_hard_min_boundary_and_below_150_cases` — **PASS**
- `test_property_commercial_totals_decimal_identities_and_zero_guards_150_cases` — **PASS**
- `test_property_currency_mismatch_never_passes_without_rate_100_cases` — **PASS**
- `test_property_single_issue_zopa_overlap_invariant_150_cases` — **PASS**
- `test_property_terminal_states_are_strictly_immutable_all_pairs` — **PASS**
- `test_property_approval_sha256_canonical_and_tamper_evident_100_cases` — **PASS**
