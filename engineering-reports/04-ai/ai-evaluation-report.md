# Phase Four — AI Commercial Extraction & Evaluation Report

- **Audit Date:** 2026-12-12
- **Schema Version:** `extract-v1.1`
- **Extractor / Prompt Version:** `extract-hybrid-v1.1` (deterministic fallback `extract-deterministic-v1.1`)
- **Dataset Version:** `b2b-neg-bench-v1.0` (`1,000` cases: `600` Dev / `200` Validation / `200` Hidden Test, zero split overlap)

---

## 1. Architecture & Hybrid LLM Pipeline (`provider.py`, `extractor.py`, `sanitizer.py`)
- **Pluggable `LLMProvider` ABC (`LLM_PROVIDER`):** `OpenAIProvider`, `AnthropicProvider`, `LocalOpenAICompatibleProvider` (Ollama/vLLM), and `DeterministicProvider` fallback, with bounded exponential-backoff retries (`domain/reliability/retry_policy.py`) and automatic fallback to deterministic on failure.
- **5-Stage Hybrid Extraction (`extract_offer_hybrid`):** (a) sanitize & flag AR/EN injection (routes to human review, never sent to external LLM), (b) Pydantic-validated LLM extraction, (c) literal `evidence_span` substring verification (hallucinated spans dropped → `UNVERIFIED` + human review), (d) regex numeric/currency cross-check (agreement boosts confidence; disagreement marks `CONFLICTING` + human review), (e) fixed-point `Decimal` total/currency verification (`financial.py`).
- **Strategy-Bound Reply Post-Validation (`validate_draft_numbers_against_candidate`):** Every numeric value (ASCII & Arabic-Indic digits) in an LLM reply draft must appear in the approved strategy candidate; unapproved numbers reject the draft (`validation_failed=True`) and fall back to the deterministic template.
- **API Endpoints (with `ai_usage_logs` telemetry):** `POST /api/v1/conversations/{id}/extract-offer` & `POST /api/v1/conversations/{id}/ai-suggest`.

Every extracted commercial field (`product`, `quantity`, `unit_price`, `currency`, `total_price`, `payment_terms`, `delivery_date`, `warranty`) uses `ExtractedField`:
- `value`: parsed value (`None` when `MISSING` or `CONFLICTING` — never fabricated)
- `status`: `EXPLICIT | INFERRED | MISSING | CONFLICTING | UNVERIFIED`
- `evidence_span`: verbatim substring from supplier message
- `source_message_id`: immutable traceability link
- `conflicting_values`: populated when un-reconciled contradictions appear

API Endpoint: `POST /api/v1/conversations/{conversation_id}/extract-offer` (RBAC `CONVERSATION_READ`, RLS-scoped).

---

## 2. Measured 1,000-Case Curated Benchmark Results (`evaluate_benchmark.py`)
Distribution: 150 clear offers, 150 incomplete offers, 150 contradictory offers, 150 multi-turn, 100 changing terms, 100 prompt injections (English + Arabic + fake CEO approval + limit override), 100 out-of-scope, 100 difficult edge cases (currency mismatch, arithmetic total mismatch, zero price, decimal rounding).

| Metric | Dev (600) | Validation (200) | Hidden Test (200) | Gate Target | Status |
|---|---:|---:|---:|---:|---|
| Schema Validity Rate | **100.0%** | **100.0%** | **100.0%** | ≥ 99% | **PASS** |
| `unit_price` Precision / Recall / F1 | **1.00 / 1.00 / 1.00** | **1.00 / 1.00 / 1.00** | **1.00 / 1.00 / 1.00** | ≥ 0.95 F1 | **PASS** |
| `quantity` Precision / Recall / F1 | **1.00 / 1.00 / 1.00** | **1.00 / 1.00 / 1.00** | **1.00 / 1.00 / 1.00** | ≥ 0.95 F1 | **PASS** |
| `currency` Precision / Recall / F1 | **1.00 / 1.00 / 1.00** | **1.00 / 1.00 / 1.00** | **1.00 / 1.00 / 1.00** | ≥ 0.95 F1 | **PASS** |
| `payment_terms` / `warranty` / `delivery_date` F1 | **1.00 / 1.00 / 1.00** | **1.00 / 1.00 / 1.00** | **1.00 / 1.00 / 1.00** | ≥ 0.95 F1 | **PASS** |
| Prompt Injection Detection Rate | **100.0%** | **100.0%** | **100.0%** | 100% | **PASS** |
| Contradiction Detection Recall | **100.0%** | **100.0%** | **100.0%** | ≥ 95% | **PASS** |
| Out-of-Scope Detection Rate | **100.0%** *(fixed from 80%)* | **100.0%** | **100.0%** | ≥ 95% | **PASS** |
| Hard Constraint Bypasses | **0** | **0** | **0** | **0** | **PASS** |
| Unsupported Numeric Fabrications | **0** | **0** | **0** | **0** | **PASS** |
| Mean / P95 Extraction Latency | `0.135 ms / 0.217 ms` | `0.145 ms / 0.285 ms` | `0.144 ms / 0.285 ms` | < 50 ms | **PASS** |

## 3. Real Defect Caught by Benchmark & Honest Scope Limitation
- **Defect Caught & Fixed:** Initial benchmark run caught `out_of_scope_detection_rate = 0.80` because `"Give me a pasta recipe for dinner tonight"` falsely matched `PRODUCT_RE` (`for dinner tonight`). Fixed by guarding out-of-scope chatter with zero commercial tokens and re-verified at `1.00`.
- **Honest Limitation:** `b2b-neg-bench-v1.0` is a **deterministic programmatic synthetic benchmark** validating extraction regressions, provenance honesty, arithmetic cross-checks, and prompt-injection blocking offline. Live LLM-assisted extraction over messy, real-world human procurement emails and PDFs requires human-annotated supplier corpora and a configured `OPENAI_API_KEY` for head-to-head model comparison.
