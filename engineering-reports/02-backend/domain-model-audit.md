# Domain Model Audit — Phase Two

## 1. Domain Isolation & Purity
All core negotiation, financial, state-machine, policy, provenance, and lead-scoring rules reside in pure Python modules under `backend/app/domain/` with **zero imports from SQLAlchemy, FastAPI, or external HTTP clients**:
- `app/domain/negotiation/financial.py` *(new in Phase 2)* — Fixed-point `Decimal` arithmetic, currency normalization/conversion tracing, and `unit_price × quantity = total_price` verification.
- `app/domain/negotiation/models.py` — Typed dataclasses & StrEnums (`IssueSpec`, `OfferEvaluation`, `ZopaResult`, `NegotiationState`, `NegotiationMode`, `OpponentConfig`).
- `app/domain/negotiation/utility.py` — Weighted multi-issue utility $U(x)=\sum w_i u_i(x_i)$ and hard/policy constraint evaluator (upgraded to `Decimal` in Phase 2).
- `app/domain/negotiation/zopa.py` — Honest single- and multi-issue ZOPA engine (upgraded to `Decimal` in Phase 2).
- `app/domain/negotiation/state_machine.py` — 8-state validated negotiation FSM.
- `app/domain/negotiation/{strategy,opponent,evaluator}.py` — Strategy ranking, `SIMULATION`-only opponent, deterministic 8-metric evaluator.
- `app/domain/policies/{models,autonomy,approval_integrity}.py` — Org policy limits, 3-mode autonomy gate, SHA-256 content binding & edited-reply policy re-validation.

## 2. Six-Point Engineering Rationale for Phase 2 Domain Changes
1. **What changed:** Added `financial.py` and `approval_integrity.py`; refactored `utility.py` and `zopa.py` from `float` to `Decimal`; hardened `negotiation_service.py` and `approval_service.py` with `FOR UPDATE` locks, `accept_negotiation()` constraint re-evaluation, content hashing, and Telegram adapter dispatch.
2. **Why necessary:** Phase Zero discovered a **P0** `NaN`/`Inf` hard-bound bypass (`TD-001`), float precision drift, missing currency mismatch checks, unlocked approval/offer concurrency races (`TD-002`, `TD-004`), and unvalidated `edited_reply` bypasses.
3. **Alternatives considered:** Adding `math.isfinite()` guards on `float` only (rejected because binary IEEE-754 floats still drift on financial rounding and totals); distributed Redis locks (rejected as unnecessary infrastructure when PostgreSQL `SELECT ... FOR UPDATE` + `UNIQUE` constraints solve row contention atomically within the same ACID transaction).
4. **Risks introduced:** Existing callers passing `NaN`, booleans, mismatched currencies, or inconsistent `total_price` now receive `422 ValidationDomainError` instead of silent coercion; migration `0006` adds `UNIQUE(session_id, round_number)` which would fail only if pre-existing duplicate rounds existed.
5. **Verification:** 36/36 unit tests PASS (`ruff` clean; 94% aggregate domain/core statement coverage; `zopa.py` 100%, `approval_integrity.py` 100%, `utility.py` 96%, `financial.py` 92%). Live Postgres `0006` migration & RLS re-run is currently **BLOCKED** pending Docker Desktop startup.
6. **Rollback:** `alembic downgrade 0005_channels_webhooks_rls` cleanly drops the unique constraint, `content_sha256`, `idempotency_key`, and `ix_doc_chunks_fts_simple`; application changes revert cleanly via git commit rollback without data loss.
