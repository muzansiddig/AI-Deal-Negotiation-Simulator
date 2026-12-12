# Acceptance Criteria — Phase One

## REQ-NEG-001 & REQ-NEG-002 (Financial Correctness & Hard Constraints)
- **Positive:** Valid multi-issue and single-issue offers within `[hard_min, hard_max]` and org discount limits evaluate deterministically with exact `Decimal` utility and `is_feasible=True`.
- **Negative:**
  - Any offer violating `hard_min`, `hard_max`, or `max_discount_pct` returns `is_feasible=False` and is rejected (`422`) when submitted by `OUR_TEAM` or passed to `accept_negotiation()`.
  - Missing required issue keys (e.g., missing `price`) raise `ValidationDomainError` (`422`) — NEVER defaulted to `0`.
  - Non-finite inputs (`NaN`, `Infinity`, `-Infinity`, `"NaN"`, `None`, `True`/`False`) raise `ValidationDomainError` (`422`) and NEVER bypass hard bounds.
  - Currency mismatch (`offer.currency != deal.currency`) raises `ValidationDomainError` (`422`) unless an explicit conversion rate is supplied and audited.
  - `unit_price * quantity != total_price` (beyond `0.01` rounding tolerance) raises `ValidationDomainError` (`422`).
- **Boundary:** Exact `hard_min`, exact `hard_max`, exact `reservation_value`, exact `target_value`, exact `max_discount_pct`, and `0.01` decimal precision boundaries evaluate accurately without IEEE-754 float drift (`Decimal("0.1") + Decimal("0.2") == Decimal("0.3")`).
- **Audit:** Every offer submission and acceptance writes a tenant-scoped `audit_logs` entry.

## REQ-NEG-003 (Honest BATNA & ZOPA)
- **Positive:** Single-issue buyer (`max=100`) vs supplier (`min=90`) yields `CALCULATED`, range `[90.00, 100.00]`, width `10.00`, midpoint `95.00` using `Decimal`.
- **Negative:** Buyer (`max=85`) vs supplier (`min=90`) yields `NO_ZOPA`, `zopa_exists=False`, `single_issue_range=None`.
- **Live Safety:** `LIVE` session with unknown counterparty bounds returns `INSUFFICIENT_DATA`, `zopa_exists=None`, `source_basis="UNAVAILABLE"`.

## REQ-NEG-005 (Concurrency & Optimistic Locking)
- Concurrent `submit_offer` / `accept` / `reject` calls against the same `NegotiationSession` acquire a DB row lock (`FOR UPDATE`).
- Only one writer succeeds per version; concurrent writers with stale `expected_version` receive `409 Conflict`.
- Database schema enforces `UNIQUE (session_id, round_number)` on `negotiation_rounds`.

## REQ-APP-001 & REQ-APP-002 (Approval Integrity & Controlled Dispatch)
- Creating an `ApprovalRequest` persists `content_sha256` of the canonical proposed payload.
- Approving with a mismatched `expected_content_sha256` fails with `409 Conflict`.
- Approving with `edited_reply` re-runs prompt-injection detection and org restricted-commitment policy checks; violations fail with `422`.
- Concurrent approvals lock the row (`FOR UPDATE`); only one succeeds and subsequent attempts return `409 Conflict`.
- Expired approvals (`expires_at < now`) transition to `EXPIRED` and return `409 Conflict`.
- Only roles with `approval:decide` (`OWNER`, `ADMIN`, `MANAGER`) may approve/reject; `SALES_AGENT`, `SUPPORT_AGENT`, `VIEWER` receive `403 Forbidden`.
- Approved Telegram replies invoke `TelegramChannelAdapter.send_message()` and store accurate `delivery_status` (`SENT` on live API OK, `QUEUED` on offline mode, `FAILED` on adapter error).

## REQ-AUTH-001 (Authentication & Secret Hygiene)
- Refresh tokens are persisted hashed in PostgreSQL; refreshing rotates the token and revokes the old one; reusing a revoked refresh token fails with `401`.
- `POST /api/v1/auth/logout` revokes the refresh token.
- Startup with `APP_ENV=production` and default/weak secrets fails fast with `RuntimeError`.
- Auth endpoints enforce rate limiting (`429 Too Many Requests` on burst abuse).
