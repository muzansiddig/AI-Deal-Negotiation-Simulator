# Deterministic Negotiation Rules Specification — Phase Two

## 1. Issue & Weight Rules (`utility.py`)
- Deals must define ≥ 1 issue with unique `issue_key` values.
- Every issue weight must be finite `Decimal` in `(0, 1]`, and $\sum w_i$ must equal `1.0000` within `±0.002`.
- Numeric issues enforce `hard_min <= hard_max` when both are specified.

## 2. Hard Commercial Constraints (Zero-Bypass Invariants)
- **Missing Terms:** Any required `issue_key` missing or `None` raises `422 ValidationDomainError` (never defaulted to `0`).
- **Non-Positive Prices:** `price`, `unit_price`, or `total_price <= 0` triggers `INVALID_NON_POSITIVE_PRICE` (`severity="HARD"`).
- **Hard Bounds:** `val < hard_min` → `HARD_MIN_VIOLATION`; `val > hard_max` → `HARD_MAX_VIOLATION`.
- **Organization Discount Ceiling:** On `price` / `unit_price`, variance beyond `max_discount_pct` → `ORG_MAX_DISCOUNT_EXCEEDED` (`HARD`); variance beyond `require_human_approval_above_discount_pct` → `HUMAN_APPROVAL_REQUIRED_DISCOUNT` (`POLICY_APPROVAL`).
- **Acceptance Gate (`negotiation_service.accept_negotiation`):** Re-evaluates `latest.terms_json` against current deal hard bounds, currency, and org policies before allowing transition to `ACCEPTED`. Infeasible offers cannot be accepted even via forged API requests.

## 3. ZOPA Rules (`zopa.py`)
- **Single-Issue Numeric (`BUYER` `LOWER_IS_BETTER`):** Overlap exists iff `buyer_max >= supplier_min`; range `[supplier_min, buyer_max]`, exact `Decimal` width and midpoint (`ROUND_HALF_UP`).
- **Single-Issue Numeric (`SELLER` `HIGHER_IS_BETTER`):** Overlap exists iff `buyer_max >= seller_min`; range `[seller_min, buyer_max]`.
- **Multi-Issue:** Evaluates numeric overlap/conflict counts and explicitly sets `single_issue_range = None` (never falsely claiming a single scalar ZOPA).
- **`LIVE` Mode Protection:** When counterparty reservation bounds are unknown, returns `status="INSUFFICIENT_DATA"`, `zopa_exists=None`, `source_basis="UNAVAILABLE"`.
