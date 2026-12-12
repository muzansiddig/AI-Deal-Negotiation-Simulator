# Financial Correctness Report — Phase Two

## 1. Arithmetic Representation & Rounding Policy
- All financial inputs, bounds, totals, discounts, taxes, and ZOPA ranges are processed via Python `decimal.Decimal` in [financial.py](file:///c:/Users/muzan/Downloads/AI-Deal-Negotiation-Simulator-main/backend/app/domain/negotiation/financial.py), [utility.py](file:///c:/Users/muzan/Downloads/AI-Deal-Negotiation-Simulator-main/backend/app/domain/negotiation/utility.py), and [zopa.py](file:///c:/Users/muzan/Downloads/AI-Deal-Negotiation-Simulator-main/backend/app/domain/negotiation/zopa.py).
- Monetary amounts quantize to `Decimal("0.01")` (`ROUND_HALF_UP`); rates/utilities quantize to `Decimal("0.0001")` (`ROUND_HALF_UP`).
- Nonlinear power curves on `(0, 1)` evaluate via `(u_lin.ln() * alpha).exp()` in `Decimal`.

## 2. Verified Financial Edge Cases (`test_phase2_financial_and_invariants.py`)
| Test Case | Expected Behavior | Measured Result (2026-12-12) |
|---|---|---|
| `19.995 × 3` with 10% discount & 15% tax | Exact `ROUND_HALF_UP` chain: gross `59.99` → disc `6.00` → net `53.99` → tax `8.10` → grand `62.09` | **PASS** |
| `0.10 × 3 == 0.30` claimed total check | Zero float drift; passes exact equality | **PASS** |
| Claimed `total_price` mismatch (`950.00` vs `1000.00`) | Rejected with `ValidationDomainError` (`422`) | **PASS** |
| 13 adversarial inputs (`nan`, `inf`, `-inf`, `"NaN"`, `"Infinity"`, `"-Infinity"`, `None`, `""`, `"   "`, `True`, `False`, `"abc"`, `{}`) | All 13 rejected before constraint comparison; zero `NaN` bypasses | **PASS (13/13)** |
| Missing `price` key | Rejected (`422`); never coerced to `0` | **PASS** |
| Zero / negative `price` | Flagged `INVALID_NON_POSITIVE_PRICE` (`is_feasible=False`) | **PASS** |
| Exact `hard_max=100.00` vs `100.01` | `100.00` feasible; `100.01` triggers `HARD_MAX_VIOLATION` | **PASS** |
| Currency mismatch (`EUR` vs `USD`) without rate | Rejected (`422`) | **PASS** |
| Currency conversion with explicit rate (`1.0850`) | Traceable `CurrencyConversionResult` (`108.50 USD`) | **PASS** |
| Invalid currency code (`"US"`) & `conversion_rate=0` | Rejected (`422`) | **PASS** |

## 3. Remaining Financial Scope
- Property-based randomized fuzzing over thousands of numeric/currency combinations will be added via `Hypothesis` in **Phase 3**.
