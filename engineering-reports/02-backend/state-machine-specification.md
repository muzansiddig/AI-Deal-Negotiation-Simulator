# State Machine Specification — Phase Two

## 1. Negotiation Session State Machine (`app/domain/negotiation/state_machine.py`)
- **States (8):** `CREATED`, `INITIALIZED`, `NEGOTIATING`, `ACCEPTED`, `REJECTED`, `DEADLOCK`, `EXPIRED`, `CANCELLED`.
- **Terminal States (immutable):** `ACCEPTED`, `REJECTED`, `DEADLOCK`, `EXPIRED`, `CANCELLED`.

| Current State | Allowed Target States | Guard / Precondition |
|---|---|---|
| `CREATED` | `INITIALIZED`, `CANCELLED` | Session created; deal has ≥ 1 issue |
| `INITIALIZED` | `NEGOTIATING`, `CANCELLED`, `EXPIRED` | First offer submitted, cancelled, or deadline passed |
| `NEGOTIATING` | `NEGOTIATING`, `ACCEPTED`, `REJECTED`, `DEADLOCK`, `EXPIRED`, `CANCELLED` | `ACCEPTED` requires feasible latest offer re-evaluated against hard constraints; `DEADLOCK` triggered when `next_round > max_rounds` or sim opponent walks away; `EXPIRED` when `deadline_at < now` |
| Terminal States | *None* | Any transition raises `ValidationDomainError` (`422`) |

- **Statement Coverage:** **100%** verified in unit tests.
- **Accountability:** Every transition records an immutable `audit_logs` entry (`negotiation.started`, `negotiation.offer_submitted`, `negotiation.accepted`, `negotiation.rejected`, `negotiation.cancelled`) with `actor_user_id` and `ip_address`.

## 2. Conversation State Machine (`app/domain/conversations/state_machine.py`)
- **States (6):** `OPEN`, `PENDING`, `WAITING_FOR_CUSTOMER`, `WAITING_FOR_HUMAN`, `RESOLVED`, `CLOSED`.
- Validated transitions with optimistic concurrency (`conversations.version`) and immutable `conversation_events` log (**97%** unit coverage).

## 3. Approval Request Lifecycle (`app/application/approval_service.py`)
- **States (5):** `PENDING`, `APPROVED`, `REJECTED`, `EXPIRED`, `CANCELLED`.
- Only `PENDING` requests can transition; row locked with `SELECT ... FOR UPDATE`; expired requests transition to `EXPIRED` and return `409 Conflict`; content digest (`content_sha256`) and policy re-validation on `edited_reply` enforced before `APPROVED`.
