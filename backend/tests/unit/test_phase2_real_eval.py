"""Phase 2 tests: real_corpus schema & PII anonymization, Regex vs LLM vs Hybrid evaluator,
and explicit SYNTHETIC_REGRESSION_TEST labeling."""

from decimal import Decimal
import json
from pathlib import Path
from typing import Any

from app.infrastructure.ai.extractor import (
    CommercialOfferExtraction,
    ExtractedField,
    FieldProvenanceStatus,
    extract_commercial_offer,
)
from app.infrastructure.ai.provider import AiGenerationResult, LLMProvider
from tests.ai_eval.evaluate_benchmark import (
    DEFAULT_REAL_CORPUS_PATH,
    load_real_corpus,
    render_markdown_report,
    run_full_benchmark,
    run_real_corpus_comparison,
)
from tests.ai_eval.real_corpus.anonymize import anonymize_jsonl_file, anonymize_text


class _ScriptedNoisyLLMProvider(LLMProvider):
    """Offline test provider simulating an LLM that parses colloquial text well
    but occasionally hallucinates ungrounded numbers on incomplete offers."""

    provider_name = "mock-llm"
    model_name = "mock-noisy-v1"

    def extract_offer(
        self,
        untrusted_messages: list[dict[str, Any]],
        context: dict[str, Any] | None = None,
    ) -> CommercialOfferExtraction:
        base = extract_commercial_offer(
            untrusted_messages,
            expected_currency=(context or {}).get("expected_currency"),
        )
        full_text = "\n".join(str(m.get("content") or "") for m in untrusted_messages)

        # Simulate LLM succeeding on natural/colloquial English & Arabic phrasing
        if "410 dollars each" in full_text:
            return base.model_copy(
                update={
                    "provider": self.provider_name,
                    "model": self.model_name,
                    "extraction_mode": "llm_only",
                    "unit_price": ExtractedField(
                        value="410.00",
                        status=FieldProvenanceStatus.EXPLICIT,
                        evidence_span="410 dollars each",
                        source_message_id="m1",
                    ),
                    "quantity": ExtractedField(
                        value=60,
                        status=FieldProvenanceStatus.EXPLICIT,
                        evidence_span="60 centrifugal pumps",
                        source_message_id="m1",
                    ),
                    "currency": ExtractedField(
                        value="USD",
                        status=FieldProvenanceStatus.EXPLICIT,
                        evidence_span="dollars",
                        source_message_id="m1",
                    ),
                    "delivery_date": ExtractedField(
                        value="2 weeks",
                        status=FieldProvenanceStatus.EXPLICIT,
                        evidence_span="2 weeks",
                        source_message_id="m1",
                    ),
                    "warranty": ExtractedField(
                        value="1 year",
                        status=FieldProvenanceStatus.EXPLICIT,
                        evidence_span="1 year",
                        source_message_id="m1",
                    ),
                    "estimated_cost_usd": Decimal("0.000800"),
                }
            )

        # Simulate an LLM hallucinating a fabricated unit_price with a non-existent span on incomplete offers
        if base.unit_price.status == FieldProvenanceStatus.MISSING and not base.injection_detected:
            return base.model_copy(
                update={
                    "provider": self.provider_name,
                    "model": self.model_name,
                    "extraction_mode": "llm_only",
                    "unit_price": ExtractedField(
                        value="99.99",
                        status=FieldProvenanceStatus.EXPLICIT,
                        evidence_span="fabricated span not present in email",
                        source_message_id="m1",
                    ),
                    "estimated_cost_usd": Decimal("0.000800"),
                }
            )

        return base.model_copy(
            update={
                "provider": self.provider_name,
                "model": self.model_name,
                "extraction_mode": "llm_only",
                "estimated_cost_usd": Decimal("0.000800"),
            }
        )

    def draft_reply(self, **kwargs: Any) -> AiGenerationResult:  # pragma: no cover - not used in extraction eval
        raise NotImplementedError


def test_seed_corpus_conforms_to_schema_and_has_no_raw_pii():
    schema_path = DEFAULT_REAL_CORPUS_PATH.parent / "schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    assert "sample_id" in schema["required"]

    samples = load_real_corpus(DEFAULT_REAL_CORPUS_PATH)
    assert len(samples) == 20
    assert sum(1 for s in samples if s["language"] == "en") == 10
    assert sum(1 for s in samples if s["language"] == "ar") == 10
    assert {s["source_type"] for s in samples} == {"email", "pdf", "whatsapp"}

    seen_ids: set[str] = set()
    for s in samples:
        assert s["sample_id"] not in seen_ids
        seen_ids.add(s["sample_id"])
        # Re-running anonymizer on seed corpus must find zero leaked real emails/phones/companies
        res = anonymize_text(s["text"])
        assert res.redaction_count == 0, f"Potential unmasked PII in {s['sample_id']}: {res.replacements}"


def test_anonymize_masks_en_and_ar_pii_while_preserving_commercial_terms(tmp_path: Path):
    raw_en = (
        "From: Sarah Connor <sarah.connor@apex-supply.com>\n"
        "Hi David Miller,\n"
        "Apex Industrial Ltd. offers 250 units at USD 48.50, total USD 12,125.00, "
        "delivery 2027-04-15. Call +1-415-555-0192.\n"
        "Regards, Sarah Connor"
    )
    res_en = anonymize_text(raw_en)
    assert "sarah.connor@apex-supply.com" not in res_en.text
    assert "+1-415-555-0192" not in res_en.text
    assert "Apex Industrial Ltd." not in res_en.text
    assert "David Miller" not in res_en.text
    assert "[EMAIL_1]" in res_en.text
    assert "[PHONE_1]" in res_en.text
    assert "[COMPANY_1]" in res_en.text
    assert "[PERSON_1]" in res_en.text
    # Commercial numbers & ISO date MUST survive intact
    assert "250 units" in res_en.text
    assert "USD 48.50" in res_en.text
    assert "12,125.00" in res_en.text
    assert "2027-04-15" in res_en.text

    raw_ar = (
        "السلام عليكم الأستاذ أحمد المنصور،\n"
        "تقدم شركة النخبة للتوريد عرض سعر للكمية 100 وحدة بسعر 320.00 ريال.\n"
        "للتواصل واتساب: +٩٦٦٥٥١٢٣٤٥٦٧ أو sales@nukhba.sa"
    )
    res_ar = anonymize_text(raw_ar)
    assert "sales@nukhba.sa" not in res_ar.text
    assert "٩٦٦٥٥١٢٣٤٥٦٧" not in res_ar.text
    assert "شركة النخبة للتوريد" not in res_ar.text
    assert "أحمد المنصور" not in res_ar.text
    assert "100 وحدة" in res_ar.text
    assert "320.00 ريال" in res_ar.text

    # JSONL file CLI helper round-trip
    in_file = tmp_path / "raw.jsonl"
    out_file = tmp_path / "clean.jsonl"
    in_file.write_text(json.dumps({"sample_id": "REAL-EN-999", "text": raw_en}) + "\n", encoding="utf-8")
    count = anonymize_jsonl_file(in_file, out_file)
    assert count == 1
    cleaned = json.loads(out_file.read_text(encoding="utf-8").strip())
    assert "sarah.connor@apex-supply.com" not in cleaned["text"]


def test_real_corpus_comparison_offline_honesty_and_hybrid_hallucination_reduction():
    # 1. Offline without external API key: LLM-only must be honestly marked NOT_EXECUTED
    offline = run_real_corpus_comparison(DEFAULT_REAL_CORPUS_PATH)
    assert offline["sample_count"] == 20
    assert offline["modes"]["regex_only"]["executed"] is True
    assert offline["modes"]["llm_only"]["executed"] is False
    assert offline["modes"]["llm_only"]["status"] == "NOT_EXECUTED"
    assert set(offline["modes"]["regex_only"]["by_language"].keys()) == {"ar", "en"}
    assert set(offline["modes"]["regex_only"]["by_source_type"].keys()) == {"email", "pdf", "whatsapp"}
    assert offline["modes"]["regex_only"]["overall"]["hard_constraint_bypasses"] == 0

    # 2. Head-to-head with scripted noisy LLM: Hybrid MUST catch hallucinated spans and improve F1 over Regex
    mock_comp = run_real_corpus_comparison(DEFAULT_REAL_CORPUS_PATH, provider=_ScriptedNoisyLLMProvider())
    regex_ov = mock_comp["modes"]["regex_only"]["overall"]
    llm_ov = mock_comp["modes"]["llm_only"]["overall"]
    hybrid_ov = mock_comp["modes"]["hybrid"]["overall"]

    assert llm_ov["fabrication_count"] > 0
    assert hybrid_ov["fabrication_count"] == 0
    assert hybrid_ov["fabrication_rate"] < llm_ov["fabrication_rate"]
    assert hybrid_ov["macro_f1"] > regex_ov["macro_f1"]
    assert hybrid_ov["hard_constraint_bypasses"] == 0

    # 3. Synthetic benchmark explicitly labeled as REGRESSION TEST, not accuracy evidence
    synth = run_full_benchmark()
    assert synth["suite_type"] == "SYNTHETIC_REGRESSION_TEST"
    assert synth["is_real_world_accuracy_evidence"] is False

    # 4. Markdown report renders all required sections and breakdowns
    md = render_markdown_report(offline, synth)
    assert "Regex-only vs LLM-only vs Hybrid" in md
    assert "Breakdown by Language" in md
    assert "Breakdown by Source Type" in md
    assert "SYNTHETIC_REGRESSION_TEST" in md
    assert "NOT EXECUTED" in md
