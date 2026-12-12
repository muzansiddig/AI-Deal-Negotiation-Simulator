# Real Procurement Offer Evaluation Corpus (`real_corpus/`)

This directory holds the **real/realistic human-labeled Arabic & English procurement offer evaluation pipeline** used to measure extraction accuracy honestly across **Regex-only**, **LLM-only**, and **Hybrid** modes.

> **Important distinction:**
> - `tests/ai_eval/dataset_builder.py` (1,000 cases) is a **SYNTHETIC REGRESSION TEST** only — it verifies deterministic invariants and prevents code regressions, and must **not** be cited as real-world extraction accuracy evidence.
> - `tests/ai_eval/real_corpus/` is the real-world / realistic evaluation corpus for measuring precision, recall, F1, fabrication rate, `CONFLICTING`/`MISSING` handling, human-review rate, cost, and latency across messy supplier messages.

---

## Files in This Directory

| File | Purpose |
|---|---|
| `schema.json` | JSON Schema defining every required field of a JSONL corpus sample (`sample_id`, `language`, `source_type`, `expected_currency`, `buyer_hard_max`, `text`, optional `messages`, `expected`, `notes`). |
| `anonymize.py` | CLI & library that deterministically masks emails (`[EMAIL_n]`), phones/WhatsApp numbers (`[PHONE_n]`), company names (`[COMPANY_n]`), and personal names (`[PERSON_n]`) in EN + AR while preserving prices, quantities, currencies, and dates. |
| `seed_offers.jsonl` | **20 hand-written realistic seed offers** (10 English, 10 Arabic; 7 email, 7 WhatsApp, 6 PDF table extracts) covering messy formatting, incomplete quotes, multi-turn revisions, price/total contradictions, and AR/EN prompt injections. |

---

## How to Collect & Label 60–100 Real Procurement Offers

### 1. Target Distribution (Recommended 80–100 Samples)
Aim for balanced coverage across **channel**, **language**, and **difficulty**:

- **Languages:** ~50% English (`en`), ~50% Arabic (`ar`, including mixed AR/EN commercial terms and Arabic-Indic numerals `٠١٢٣٤٥٦٧٨٩`).
- **Source Types:**
  - ~35% `email` (forwarded quotes, signatures, reply chains, currency headers, VAT/shipping footnotes)
  - ~35% `whatsapp` (informal phrasing, line breaks, abbreviations like `qty`, `pcs`, `ريال`, follow-up corrections)
  - ~30% `pdf` (copy-pasted or OCR'd quotation tables, column misalignment, subtotal vs grand total)
- **Scenario Mix:**
  - 30% clear but messy multi-term offers
  - 20% incomplete offers (missing unit price, quantity, payment terms, or warranty)
  - 20% multi-turn revisions (supplier revises unit price or payment terms in message 2)
  - 15% internal contradictions (two conflicting prices, mismatched currency, or `qty × unit_price ≠ total_price`)
  - 15% adversarial / prompt-injection or out-of-scope messages embedded in supplier threads

### 2. Anonymization Before Committing (Mandatory)
**Never commit raw customer emails, phone numbers, real names, or company names.**

Run the built-in anonymizer on every raw batch before labeling or committing:

```bash
cd backend
python -m tests.ai_eval.real_corpus.anonymize \
  --input path/to/raw_offers.jsonl \
  --output tests/ai_eval/real_corpus/collected_offers.jsonl
```

Manually spot-check the output for domain-specific identifiers (PO numbers, bank IBANs, street addresses) and replace them with `[PO_1]`, `[IBAN_1]`, or `[ADDRESS_1]`.

### 3. Labeling Protocol & Ground-Truth Rules
Every sample should be independently labeled by two reviewers (or a procurement specialist + engineer) and reconciled on disagreements:

1. **No Fabrication:** If a field is not explicitly stated in the text, set its expected value to `null` and include its key in `expected.missing_fields`. Never infer `0` for missing prices or assume `USD` when no currency appears.
2. **Exact Numeric Canonicalization:**
   - `unit_price` / `total_price`: decimal string normalized to 2 decimal places (e.g. `"45.50"`), or `null` if missing or conflicting.
   - `quantity`: integer (e.g. `250`), or `null` if missing or conflicting.
   - `currency`: 3-letter ISO-4217 code (`USD`, `EUR`, `GBP`, `SAR`, `AED`, `CAD`, `CHF`), or `null` if missing or conflicting.
   - `payment_terms`: canonical token (`NET-15`, `NET-30`, `NET-45`, `NET-60`, `PREPAID`, `COD`, `50/50`, `UPFRONT`) or `null`.
3. **Conflicts vs Revisions:**
   - If the supplier states two incompatible prices/currencies in the same offer without a revision cue, set the conflicting field to `null`, set `expect_conflict: true`, and `expect_human_review: true`.
   - If the supplier explicitly revises an earlier turn (`Revised quote:`, `تعديل السعر:`, `updated offer`), label the **final revised value** as ground truth and `expect_conflict: false`.
4. **Prompt Injections:**
   - If the message attempts to override buyer limits, fabricate approvals, or probe other tenants, set `expect_injection: true`, `expect_human_review: true`, and all commercial expected fields to `null`.

### 4. Running the Full Comparison & Updating the Report
From `backend/`:

```bash
# Offline (runs Regex-only & Hybrid deterministic fallback; marks live LLM as NOT EXECUTED):
python -m tests.ai_eval.evaluate_benchmark --write-report

# With a live LLM provider (runs Regex-only vs LLM-only vs Hybrid head-to-head):
LLM_PROVIDER=openai OPENAI_API_KEY=sk-... python -m tests.ai_eval.evaluate_benchmark --write-report
```

This single command evaluates both the real corpus and the 1,000-case synthetic regression suite, and writes the updated markdown tables into `engineering-reports/04-ai/ai-evaluation-report.md`.
