# Concurrency & Transaction Integrity Report — Phase Two

## 1. Concurrency Controls Implemented in Phase Two
| Critical Path | Previous Vulnerability (Phase Zero) | Phase Two Fix | File Reference |
|---|---|---|---|
| **Offer Submission (`submit_offer`)** | Checked `session.version != expected_version` in Python without DB row lock; concurrent requests could race and insert duplicate `round_number`. | Added `.with_for_update(of=NegotiationSession)` row lock + DB `UNIQUE(session_id, round_number)` in migration `0006`. Second concurrent writer waits for lock, sees incremented `version`, and receives `409 Conflict`. | `backend/app/application/negotiation_service.py`, `0006_phase2_*.py` |
| **Accept / Reject (`accept_negotiation`, `reject_negotiation`)** | Checked `session.version` without row lock; could race with concurrent offer submission. | Added `.with_for_update(of=NegotiationSession)` + fresh re-evaluation of latest offer hard constraints before `ACCEPTED`. | `backend/app/application/negotiation_service.py` |
| **Human Approval (`approve_request`, `reject_request`)** | Checked `req.status != 'PENDING'` without row lock; concurrent reviewer clicks could dispatch duplicate messages. | Added `.with_for_update()` on `ApprovalRequest` and `Conversation` + `content_sha256` verification + `idempotency_key` partial unique index in migration `0006`. | `backend/app/application/approval_service.py`, `0006_phase2_*.py` |
| **Inbound Telegram Webhooks (`ingest_telegram_webhook`)** | Already protected by `UNIQUE(connected_account_id, external_event_id)` + `IntegrityError` rollback returning `duplicate_ignored`. | Preserved; verified in Milestone 5 integration test. | `backend/app/application/channel_service.py` |

## 2. Remaining Concurrency & Outbox Work
- **Live Concurrent Threading Test on PostgreSQL 16:** Will be executed against `nexa-postgres` as soon as Docker Desktop is running to empirically prove zero race failures under parallel HTTP requests.
- **Transactional Outbox Worker (`TD-008`):** Planned for **Phase 7 (Reliability Engineering)** so outbound Telegram & OpenAI calls execute asynchronously via `background_jobs` (`SELECT ... FOR UPDATE SKIP LOCKED`) with bounded retries and dead-letter handling.
