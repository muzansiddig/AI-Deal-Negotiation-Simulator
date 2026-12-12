# Risk-Based Test Plan — Phase One

## Priority Ordering by Failure Impact

### Tier 1 — P0 Invariants (Must Pass Before Any Feature Expansion)
1. **Financial Precision & Boundary Safety (`TD-001`):**
   - Test `Decimal` arithmetic (`0.1 + 0.2 == 0.3`, rounding `ROUND_HALF_UP`, large B2B values `$999,999,999.99`).
   - Negative tests: `NaN`, `Inf`, `-Inf`, `None`, `""`, `True`, `False`, negative price, zero quantity, missing required terms, mismatched currency (`EUR` vs `USD`), inconsistent `unit_price * quantity != total_price`.
2. **Hard Constraint & Acceptance Protection (`REQ-NEG-001`, `REQ-NEG-004`):**
   - Attempt accepting an offer violating `hard_min`, `hard_max`, or `max_discount_pct` directly via service & API.
   - Attempt re-accepting/mutating terminal sessions (`ACCEPTED`, `REJECTED`, `DEADLOCK`, `EXPIRED`, `CANCELLED`).
3. **Approval Integrity & External Dispatch (`TD-002`):**
   - Content hash (`content_sha256`) mismatch rejected (`409`).
   - Edited reply violating restricted commitments or containing prompt injection rejected (`422`).
   - Expired approval transitions to `EXPIRED` and rejects (`409`).
   - Double approval / concurrent approval produces at most one message (`FOR UPDATE` + `409`).
   - Telegram conversation approval routes through `TelegramChannelAdapter` with honest delivery status.

### Tier 2 — P1 Multi-Tenancy, Concurrency & Security
4. **PostgreSQL 16 RLS & Concurrency (`TD-004`):**
   - Verify migration `0006` upgrade/downgrade/upgrade round-trip on live PostgreSQL 16.
   - Verify `UNIQUE(session_id, round_number)` blocks duplicate round insertion at DB level.
   - Verify `FOR UPDATE` locking + optimistic `expected_version` returns `409 Conflict`.
5. **Authentication & Dependency Security (`TD-003`, `TD-006`):**
   - Refresh token rotation/revocation, `/auth/logout`, rate limiting (`429`), production secret guard, and `zod` vulnerability remediation (Phase 5).

### Tier 3 — P2 AI Evaluation, Performance, Reliability & UX
6. **AI Commercial Offer Extraction & Benchmark (Phase 4):** Curated evaluation harness measuring field precision/recall/F1, missing-field honesty, conflict detection, and prompt-injection resistance.
7. **Frontend Vitest + Playwright E2E + axe-core WCAG 2.2 AA (Phase 3 & 8).**
8. **k6 Load/Stress/Soak + `EXPLAIN ANALYZE` + Backup/Restore Drill (Phase 6 & 7).**
