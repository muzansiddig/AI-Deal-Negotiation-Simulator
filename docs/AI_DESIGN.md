# AI Architecture & Governance — NexaNegotiation

## 1. Core Principle: Deterministic Business Math, Governed LLM Communication
NexaNegotiation strictly separates **deterministic calculation & policy enforcement** from **natural-language AI assistance**:
- **Never delegated to an LLM:** Multi-issue utility scoring ($U(x)=\sum w_i u_i(x_i)$), BATNA/ZOPA calculation, hard/org discount limits, BANT lead qualification scores, conversation/negotiation FSM transitions, and autonomy decisions.
- **Delegated to AI (with strict guardrails):** Intent classification, grounded draft replies using tenant Knowledge Base citations, and optional semantic commentary.

## 2. Grounded Retrieval (PostgreSQL FTS)
- Tenant KB documents are split into chunks and indexed with PostgreSQL GIN `to_tsvector`.
- Queries are strictly RLS-scoped to the active organization and exclude soft-deleted documents (`is_deleted = false`).
- Every retrieved chunk includes `(document_id, title, version, chunk_index, score)` for auditability and citations.
- When no relevant KB chunk matches, the system honestly indicates insufficient knowledge and escalates to human approval instead of hallucinating terms or prices.

## 3. Structured Outputs & Provider Adapter
- `backend/app/infrastructure/ai/schemas.py` enforces strict Pydantic validation (`AiSuggestionOutput`: `reply_text`, `detected_intent`, `confidence`, `proposed_discount_percent`, `citations`, `requires_escalation`, `reasoning_summary`).
- `backend/app/infrastructure/ai/provider.py` calls the OpenAI Chat Completions API when `OPENAI_API_KEY` is configured and transparently falls back to `deterministic-grounded-fallback` when running offline without an API key.

## 4. Backend-Enforced Autonomy Modes (`autonomy.py`)
1. **`COPILOT`:** AI always outputs `DRAFT_ONLY` (never auto-sends).
2. **`SUPERVISED_AUTONOMY`:** AI routes every reply through `approval_requests` (`REQUIRE_APPROVAL`) for human review.
3. **`CONTROLLED_AUTONOMY`:** Permits `SEND_DIRECTLY` **only** when confidence meets policy threshold, no prompt injection is detected, KB grounding is sufficient, and no discount or high-risk constraint is triggered; otherwise escalates to `REQUIRE_APPROVAL` or `BLOCKED`.

## 5. AI Telemetry (`ai_usage_logs`)
Every AI invocation records provider, model, prompt version, input/output tokens, estimated cost USD, latency ms, validation failure boolean, and prompt-injection detection boolean—aggregated transparently in `/api/v1/analytics/overview`.
