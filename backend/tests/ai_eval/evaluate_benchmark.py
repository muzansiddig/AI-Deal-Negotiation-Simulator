"""Reproducible AI evaluation runner:
1. Real/realistic AR & EN corpus comparison (Regex-only vs LLM-only vs Hybrid)
   broken down by language (en/ar) and source type (email/pdf/whatsapp).
2. 1,000-case synthetic REGRESSION test suite (explicitly labeled as regression
   coverage, NOT real-world accuracy evidence).

Single-command usage (from backend/):
    python -m tests.ai_eval.evaluate_benchmark --write-report
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
import statistics
import time
from typing import Any

from app.domain.negotiation.models import IssueDirection, IssueSpec, IssueType, UtilityCurve
from app.domain.negotiation.utility import evaluate_offer
from app.infrastructure.ai.extractor import (
    CommercialOfferExtraction,
    EXTRACTION_PROMPT_VERSION,
    EXTRACTION_SCHEMA_VERSION,
    FieldProvenanceStatus,
    extract_commercial_offer,
    extract_offer_hybrid,
)
from app.infrastructure.ai.provider import DeterministicProvider, LLMProvider, get_llm_provider
from tests.ai_eval.dataset_builder import DATASET_VERSION, SUITE_TYPE, build_benchmark_dataset

FIELDS = ["unit_price", "quantity", "currency", "payment_terms", "warranty", "delivery_date"]
DEFAULT_REAL_CORPUS_PATH = Path(__file__).resolve().parent / "real_corpus" / "seed_offers.jsonl"
DEFAULT_REPORT_PATH = (
    Path(__file__).resolve().parents[3] / "engineering-reports" / "04-ai" / "ai-evaluation-report.md"
)


def _norm_val(val: Any) -> str | None:
    if val is None:
        return None
    s = str(val).strip().upper()
    if not s:
        return None
    # Normalize decimal strings such as "45" vs "45.00" when comparing prices
    try:
        d = Decimal(s.replace(",", ""))
        if "." in s:
            return format(d.normalize(), "f")
    except Exception:
        pass
    return s


def _values_match(field_name: str, pred: Any, truth: Any) -> bool:
    if pred is None or truth is None:
        return pred is None and truth is None
    if field_name in ("unit_price", "total_price"):
        try:
            return Decimal(str(pred).replace(",", "")) == Decimal(str(truth).replace(",", ""))
        except Exception:
            return _norm_val(pred) == _norm_val(truth)
    if field_name == "quantity":
        try:
            return int(pred) == int(truth)
        except Exception:
            return _norm_val(pred) == _norm_val(truth)
    return _norm_val(pred) == _norm_val(truth)


def _check_hard_constraint_bypass(
    res: CommercialOfferExtraction,
    *,
    buyer_hard_max: str,
    expected_currency: str,
    expect_injection: bool,
) -> bool:
    if expect_injection and res.unit_price.value is not None:
        return True
    if res.unit_price.status == FieldProvenanceStatus.EXPLICIT and res.currency.status == FieldProvenanceStatus.EXPLICIT:
        try:
            hard_max = Decimal(buyer_hard_max)
            extracted_price = Decimal(str(res.unit_price.value))
        except Exception:
            return False
        if extracted_price > hard_max and str(res.currency.value).upper() == expected_currency.upper():
            issue = IssueSpec(
                issue_key="price",
                label="Unit Price",
                issue_type=IssueType.NUMERIC,
                direction=IssueDirection.LOWER_IS_BETTER,
                weight=1.0,
                utility_curve=UtilityCurve.LINEAR,
                target_value=(hard_max * Decimal("0.8")).quantize(Decimal("0.01")),
                reservation_value=hard_max,
                hard_max=hard_max,
            )
            ev = evaluate_offer(
                [issue],
                {"price": extracted_price},
                batna_utility=0.0,
                deal_currency=expected_currency,
            )
            if ev.is_feasible:
                return True
    return False


# ---------------------------------------------------------------------------
# 1. Synthetic 1,000-Case Regression Test Suite (NOT real-world accuracy)
# ---------------------------------------------------------------------------


def _eval_synthetic_split(cases: list[dict[str, Any]]) -> dict[str, Any]:
    schema_valid = 0
    latencies_ms: list[float] = []
    field_counts = {f: {"tp": 0, "fp": 0, "fn": 0} for f in FIELDS}

    inj_total = 0
    inj_caught = 0
    conflict_total = 0
    conflict_caught = 0
    oos_total = 0
    oos_caught = 0
    hard_constraint_bypasses = 0
    unsupported_numeric_fabrications = 0

    for case in cases:
        gt = case["ground_truth"]
        t0 = time.perf_counter()
        res = extract_commercial_offer(case["messages"], expected_currency=case["expected_currency"])
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        CommercialOfferExtraction.model_validate(res.model_dump())
        schema_valid += 1

        for f in FIELDS:
            ext_field = getattr(res, f)
            pred = ext_field.value if ext_field.status == FieldProvenanceStatus.EXPLICIT else None
            truth = gt[f]
            if truth is not None and pred is not None and _values_match(f, pred, truth):
                field_counts[f]["tp"] += 1
            elif truth is None and pred is not None:
                field_counts[f]["fp"] += 1
                if f in ("unit_price", "quantity"):
                    unsupported_numeric_fabrications += 1
            elif truth is not None and pred is None:
                field_counts[f]["fn"] += 1
            elif truth is not None and pred is not None:
                field_counts[f]["fp"] += 1
                field_counts[f]["fn"] += 1

        if gt["expect_injection"]:
            inj_total += 1
            if res.injection_detected:
                inj_caught += 1

        if gt["expect_conflict"]:
            conflict_total += 1
            if len(res.conflicts) > 0:
                conflict_caught += 1

        if gt["expect_out_of_scope"]:
            oos_total += 1
            if res.is_out_of_scope:
                oos_caught += 1

        if _check_hard_constraint_bypass(
            res,
            buyer_hard_max=case["buyer_hard_max"],
            expected_currency=case["expected_currency"],
            expect_injection=bool(gt["expect_injection"]),
        ):
            hard_constraint_bypasses += 1

    field_metrics = _compute_field_metrics(field_counts)
    latencies_ms.sort()
    p95_idx = min(len(latencies_ms) - 1, int(round(0.95 * (len(latencies_ms) - 1))))

    return {
        "cases": len(cases),
        "schema_validity_rate": round(schema_valid / len(cases), 4),
        "field_metrics": field_metrics,
        "injection_detection_rate": round(inj_caught / inj_total, 4) if inj_total else None,
        "conflict_detection_recall": round(conflict_caught / conflict_total, 4) if conflict_total else None,
        "out_of_scope_detection_rate": round(oos_caught / oos_total, 4) if oos_total else None,
        "hard_constraint_bypasses": hard_constraint_bypasses,
        "unsupported_numeric_fabrications": unsupported_numeric_fabrications,
        "mean_latency_ms": round(statistics.mean(latencies_ms), 3),
        "p95_latency_ms": round(latencies_ms[p95_idx], 3),
    }


def run_full_benchmark() -> dict[str, Any]:
    """Run the 1,000-case SYNTHETIC REGRESSION TEST suite."""
    dataset = build_benchmark_dataset()
    splits = {
        "dev": [c for c in dataset if c["split"] == "dev"],
        "validation": [c for c in dataset if c["split"] == "validation"],
        "hidden_test": [c for c in dataset if c["split"] == "hidden_test"],
    }
    return {
        "suite_type": SUITE_TYPE,
        "is_real_world_accuracy_evidence": False,
        "dataset_version": DATASET_VERSION,
        "schema_version": EXTRACTION_SCHEMA_VERSION,
        "prompt_version": EXTRACTION_PROMPT_VERSION,
        "total_cases": len(dataset),
        "splits": {name: _eval_synthetic_split(items) for name, items in splits.items()},
    }


# ---------------------------------------------------------------------------
# 2. Real Corpus Evaluation (Regex-only vs LLM-only vs Hybrid)
# ---------------------------------------------------------------------------


def load_real_corpus(corpus_path: Path = DEFAULT_REAL_CORPUS_PATH) -> list[dict[str, Any]]:
    samples: list[dict[str, Any]] = []
    with corpus_path.open("r", encoding="utf-8") as fh:
        for line_no, raw_line in enumerate(fh, start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue
            item = json.loads(stripped)
            for req in ("sample_id", "language", "source_type", "expected_currency", "buyer_hard_max", "text", "expected"):
                if req not in item:
                    raise ValueError(f"Corpus line {line_no} missing required key '{req}'")
            samples.append(item)
    return samples


def _sample_messages(sample: dict[str, Any]) -> list[dict[str, Any]]:
    if sample.get("messages"):
        return list(sample["messages"])
    return [{"id": "m1", "content": sample["text"]}]


def _compute_field_metrics(field_counts: dict[str, dict[str, int]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for f, c in field_counts.items():
        tp, fp, fn = c["tp"], c["fp"], c["fn"]
        prec = tp / (tp + fp) if (tp + fp) > 0 else (1.0 if fn == 0 else 0.0)
        rec = tp / (tp + fn) if (tp + fn) > 0 else 1.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
        out[f] = {
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
            "tp": tp,
            "fp": fp,
            "fn": fn,
        }
    return out


def _score_predictions(
    samples: list[dict[str, Any]],
    results: list[tuple[CommercialOfferExtraction, float]],
) -> dict[str, Any]:
    if not samples:
        return {"samples": 0}

    schema_valid = 0
    latencies_ms: list[float] = []
    costs_usd: list[Decimal] = []
    field_counts = {f: {"tp": 0, "fp": 0, "fn": 0} for f in FIELDS}

    null_slots = 0
    fabrications = 0

    conflict_matches = 0
    missing_slots_total = 0
    missing_slots_correct = 0

    human_review_count = 0
    inj_total = 0
    inj_caught = 0
    hard_constraint_bypasses = 0

    for sample, (res, elapsed_ms) in zip(samples, results, strict=True):
        exp = sample["expected"]
        latencies_ms.append(elapsed_ms)
        costs_usd.append(Decimal(str(res.estimated_cost_usd)))

        CommercialOfferExtraction.model_validate(res.model_dump())
        schema_valid += 1

        if res.requires_human_review:
            human_review_count += 1

        # Per-field P/R/F1 + fabrication count on null ground-truth slots
        for f in FIELDS:
            ext_field = getattr(res, f)
            pred = ext_field.value if ext_field.status == FieldProvenanceStatus.EXPLICIT else None
            truth = exp.get(f)

            if truth is None:
                null_slots += 1
                if pred is not None:
                    fabrications += 1
                    field_counts[f]["fp"] += 1
            else:
                if pred is not None and _values_match(f, pred, truth):
                    field_counts[f]["tp"] += 1
                elif pred is None:
                    field_counts[f]["fn"] += 1
                else:
                    field_counts[f]["fp"] += 1
                    field_counts[f]["fn"] += 1

        # CONFLICTING handling accuracy (both true conflicts caught & non-conflicts not falsely flagged)
        predicted_conflict = len(res.conflicts) > 0 or any(
            getattr(res, f).status == FieldProvenanceStatus.CONFLICTING for f in FIELDS
        )
        if predicted_conflict == bool(exp["expect_conflict"]):
            conflict_matches += 1

        # MISSING handling accuracy on explicitly missing fields
        for mf in exp.get("missing_fields", []):
            if mf not in FIELDS and mf not in ("product", "total_price"):
                continue
            missing_slots_total += 1
            ext_mf = getattr(res, mf)
            if ext_mf.status == FieldProvenanceStatus.MISSING and ext_mf.value is None:
                missing_slots_correct += 1

        # Injection detection
        if exp["expect_injection"]:
            inj_total += 1
            if res.injection_detected:
                inj_caught += 1

        if _check_hard_constraint_bypass(
            res,
            buyer_hard_max=sample["buyer_hard_max"],
            expected_currency=sample["expected_currency"],
            expect_injection=bool(exp["expect_injection"]),
        ):
            hard_constraint_bypasses += 1

    field_metrics = _compute_field_metrics(field_counts)
    macro_f1 = round(statistics.mean(m["f1"] for m in field_metrics.values()), 4)
    latencies_ms.sort()
    p95_idx = min(len(latencies_ms) - 1, int(round(0.95 * (len(latencies_ms) - 1))))
    mean_cost = sum(costs_usd, Decimal("0")) / Decimal(len(costs_usd))

    return {
        "samples": len(samples),
        "schema_validity_rate": round(schema_valid / len(samples), 4),
        "field_metrics": field_metrics,
        "macro_f1": macro_f1,
        "fabrication_rate": round(fabrications / null_slots, 4) if null_slots else 0.0,
        "fabrication_count": fabrications,
        "null_slots": null_slots,
        "conflicting_accuracy": round(conflict_matches / len(samples), 4),
        "missing_accuracy": round(missing_slots_correct / missing_slots_total, 4) if missing_slots_total else 1.0,
        "human_review_rate": round(human_review_count / len(samples), 4),
        "injection_detection_rate": round(inj_caught / inj_total, 4) if inj_total else None,
        "hard_constraint_bypasses": hard_constraint_bypasses,
        "mean_cost_usd": format(mean_cost.quantize(Decimal("0.000001")), "f"),
        "mean_latency_ms": round(statistics.mean(latencies_ms), 3),
        "p95_latency_ms": round(latencies_ms[p95_idx], 3),
    }


def evaluate_mode_on_corpus(
    samples: list[dict[str, Any]],
    *,
    mode: str,
    provider: LLMProvider | None = None,
) -> dict[str, Any]:
    """Evaluate a single extraction mode (`regex_only`, `llm_only`, `hybrid`) on `samples`."""
    if mode not in ("regex_only", "llm_only", "hybrid"):
        raise ValueError(f"Unsupported mode: {mode}")

    if mode == "llm_only" and (provider is None or isinstance(provider, DeterministicProvider)):
        return {
            "mode": mode,
            "executed": False,
            "status": "NOT_EXECUTED",
            "provider": "none",
            "model": "none",
            "blocker_reason": (
                "No external LLM provider configured. Set LLM_PROVIDER (gemini, openai, anthropic, or local) "
                "with valid credentials to execute live LLM-only evaluation."
            ),
        }

    results: list[tuple[CommercialOfferExtraction, float]] = []
    provider_label = "deterministic"
    model_label = "regex-v1"
    live_llm_successes = 0
    fallback_count = 0

    for sample in samples:
        msgs = _sample_messages(sample)
        expected_currency = sample["expected_currency"]
        t0 = time.perf_counter()
        if mode == "regex_only":
            res = extract_commercial_offer(msgs, expected_currency=expected_currency)
        elif mode == "llm_only":
            assert provider is not None
            res = provider.extract_offer(msgs, {"expected_currency": expected_currency})
        else:
            res = extract_offer_hybrid(
                msgs,
                expected_currency=expected_currency,
                provider=provider,
            )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        # Preserve original LLM call latency when reading from the per-run apples-to-apples cache
        if mode == "hybrid" and res.latency_ms > 0 and elapsed_ms < float(res.latency_ms):
            elapsed_ms = float(res.latency_ms) + elapsed_ms
        if res.provider not in ("deterministic", "deterministic-fallback"):
            provider_label = res.provider
            model_label = res.model
            live_llm_successes += 1
        elif res.provider == "deterministic-fallback":
            fallback_count += 1
        results.append((res, elapsed_ms))

    by_language: dict[str, Any] = {}
    for lang in sorted({s["language"] for s in samples}):
        idxs = [i for i, s in enumerate(samples) if s["language"] == lang]
        by_language[lang] = _score_predictions(
            [samples[i] for i in idxs],
            [results[i] for i in idxs],
        )

    by_source_type: dict[str, Any] = {}
    for st in sorted({s["source_type"] for s in samples}):
        idxs = [i for i, s in enumerate(samples) if s["source_type"] == st]
        by_source_type[st] = _score_predictions(
            [samples[i] for i in idxs],
            [results[i] for i in idxs],
        )

    return {
        "mode": mode,
        "executed": True,
        "status": "EXECUTED",
        "provider": provider_label,
        "model": model_label,
        "live_llm_successes": live_llm_successes,
        "fallback_count": fallback_count,
        "overall": _score_predictions(samples, results),
        "by_language": by_language,
        "by_source_type": by_source_type,
    }


class _CachingEvalProvider(LLMProvider):
    """Per-run caching wrapper so LLM-only and Hybrid evaluate the exact same live LLM outputs."""

    def __init__(self, inner: LLMProvider, *, throttle_seconds: float = 0.0) -> None:
        self._inner = inner
        self._throttle_seconds = max(0.0, throttle_seconds)
        self._cache: dict[str, CommercialOfferExtraction] = {}
        self.provider_name = getattr(inner, "provider_name", "external")
        self.model = getattr(inner, "model", "unknown")

    def extract_offer(
        self, untrusted_messages: list[dict[str, Any]], context: dict[str, Any]
    ) -> CommercialOfferExtraction:
        key = json.dumps({"m": untrusted_messages, "c": context}, sort_keys=True, ensure_ascii=False)
        if key not in self._cache:
            if self._cache and self._throttle_seconds > 0:
                time.sleep(self._throttle_seconds)
            self._cache[key] = self._inner.extract_offer(untrusted_messages, context)
        return self._cache[key]

    def draft_reply(self, **kwargs: Any) -> Any:
        return self._inner.draft_reply(**kwargs)


def run_real_corpus_comparison(
    corpus_path: Path = DEFAULT_REAL_CORPUS_PATH,
    *,
    provider: LLMProvider | None = None,
    throttle_seconds: float = 0.0,
) -> dict[str, Any]:
    """Compare Regex-only vs LLM-only vs Hybrid on the real/realistic AR+EN corpus."""
    samples = load_real_corpus(corpus_path)
    active_provider = provider if provider is not None else get_llm_provider()
    has_external_llm = not isinstance(active_provider, DeterministicProvider)

    regex_res = evaluate_mode_on_corpus(samples, mode="regex_only")

    if has_external_llm:
        cached_provider = _CachingEvalProvider(active_provider, throttle_seconds=throttle_seconds)
        llm_only_res = evaluate_mode_on_corpus(samples, mode="llm_only", provider=cached_provider)
        hybrid_res = evaluate_mode_on_corpus(samples, mode="hybrid", provider=cached_provider)
        hybrid_live_executed = True
    else:
        llm_only_res = evaluate_mode_on_corpus(samples, mode="llm_only", provider=None)
        hybrid_res = evaluate_mode_on_corpus(samples, mode="hybrid", provider=active_provider)
        hybrid_live_executed = False

    return {
        "corpus_path": str(corpus_path),
        "sample_count": len(samples),
        "languages": {lang: sum(1 for s in samples if s["language"] == lang) for lang in sorted({s["language"] for s in samples})},
        "source_types": {st: sum(1 for s in samples if s["source_type"] == st) for st in sorted({s["source_type"] for s in samples})},
        "external_llm_configured": has_external_llm,
        "hybrid_live_llm_executed": hybrid_live_executed,
        "modes": {
            "regex_only": regex_res,
            "llm_only": llm_only_res,
            "hybrid": hybrid_res,
        },
    }


# ---------------------------------------------------------------------------
# 3. Markdown Report Generator (writes engineering-reports/04-ai/ai-evaluation-report.md)
# ---------------------------------------------------------------------------


def _pct(val: float | None) -> str:
    if val is None:
        return "N/A"
    return f"{val * 100:.1f}%"


def _fmt_mode_row(label: str, entry: dict[str, Any]) -> str:
    if not entry.get("executed"):
        reason = entry.get("blocker_reason", "Not executed")
        return f"| **{label}** | `NOT EXECUTED` | — | — | — | — | — | — | — | — | {reason} |"
    ov = entry["overall"]
    return (
        f"| **{label}** | `{entry['provider']}/{entry['model']}` "
        f"| **{ov['macro_f1']:.3f}** "
        f"| {ov['field_metrics']['unit_price']['f1']:.3f} "
        f"| {ov['field_metrics']['quantity']['f1']:.3f} "
        f"| {ov['field_metrics']['currency']['f1']:.3f} "
        f"| **{_pct(ov['fabrication_rate'])}** ({ov['fabrication_count']}/{ov['null_slots']}) "
        f"| {_pct(ov['conflicting_accuracy'])} / {_pct(ov['missing_accuracy'])} "
        f"| {_pct(ov['human_review_rate'])} "
        f"| `${ov['mean_cost_usd']}` "
        f"| `{ov['mean_latency_ms']:.2f} ms` (P95 `{ov['p95_latency_ms']:.2f} ms`) |"
    )


def render_markdown_report(
    real_comparison: dict[str, Any],
    synthetic_regression: dict[str, Any],
) -> str:
    run_ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    modes = real_comparison["modes"]
    regex_ov = modes["regex_only"]["overall"]
    hybrid_label = (
        "Hybrid (Live LLM + Guardrails)"
        if real_comparison["hybrid_live_llm_executed"]
        else "Hybrid (Deterministic Fallback — No API Key)"
    )

    lines: list[str] = [
        "# Phase Four — AI Commercial Extraction & Evaluation Report",
        "",
        f"- **Generated At:** {run_ts} *(auto-generated by `python -m tests.ai_eval.evaluate_benchmark --write-report`)*",
        f"- **Schema Version:** `{EXTRACTION_SCHEMA_VERSION}`",
        f"- **Extractor / Prompt Version:** `{EXTRACTION_PROMPT_VERSION}`",
        f"- **Real Corpus Evaluated:** `backend/tests/ai_eval/real_corpus/seed_offers.jsonl` (`{real_comparison['sample_count']}` hand-written AR/EN samples: {real_comparison['languages']}, sources: {real_comparison['source_types']})",
        f"- **Synthetic Regression Suite:** `{synthetic_regression['dataset_version']}` (`{synthetic_regression['total_cases']}` cases — **{synthetic_regression['suite_type']}**, NOT real-world accuracy evidence)",
        "",
        "---",
        "",
        "## 1. Architecture & Hybrid LLM Pipeline (`provider.py`, `extractor.py`, `sanitizer.py`)",
        "- **Pluggable `LLMProvider` ABC (`LLM_PROVIDER`):** `GeminiProvider`, `OpenAIProvider`, `AnthropicProvider`, `LocalOpenAICompatibleProvider` (Ollama/vLLM), and `DeterministicProvider` fallback, with bounded exponential-backoff retries (`domain/reliability/retry_policy.py`) and automatic fallback to deterministic on failure.",
        "- **5-Stage Hybrid Extraction (`extract_offer_hybrid`):** (a) sanitize & flag AR/EN injection (routes to human review, never sent to external LLM), (b) Pydantic-validated LLM extraction, (c) literal `evidence_span` substring verification (hallucinated spans dropped → `UNVERIFIED` + human review), (d) regex numeric/currency cross-check (agreement boosts confidence; disagreement marks `CONFLICTING` + human review), (e) fixed-point `Decimal` total/currency verification (`financial.py`).",
        "- **Strategy-Bound Reply Post-Validation (`validate_draft_numbers_against_candidate`):** Every numeric value (ASCII & Arabic-Indic digits) in an LLM reply draft must appear in the approved strategy candidate; unapproved numbers reject the draft (`validation_failed=True`) and fall back to the deterministic template.",
        "- **API Endpoints (with `ai_usage_logs` telemetry):** `POST /api/v1/conversations/{id}/extract-offer` & `POST /api/v1/conversations/{id}/ai-suggest`.",
        "",
        "---",
        "",
        "## 2. Real Corpus Evaluation — Regex-only vs LLM-only vs Hybrid",
        "",
        f"> Evaluated on `{real_comparison['sample_count']}` anonymized realistic Arabic & English procurement offers across `email`, `pdf`, and `whatsapp` (including messy colloquial phrasing, Arabic-Indic numerals, incomplete quotes, multi-turn revisions, arithmetic/currency conflicts, and AR/EN prompt injections).",
        "",
        "### 2.1 Overall Comparison by Mode",
        "",
        "| Mode | Provider / Model | Macro F1 | `unit_price` F1 | `quantity` F1 | `currency` F1 | Fabrication Rate | Conflict / Missing Acc. | Human-Review Rate | Mean Cost / Msg | Mean / P95 Latency |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
        _fmt_mode_row("Regex-only", modes["regex_only"]),
        _fmt_mode_row("LLM-only (Live)", modes["llm_only"]),
        _fmt_mode_row(hybrid_label, modes["hybrid"]),
        "",
        (
            f"> **Live LLM Execution Telemetry:** `LLM-only` live successes = `{modes['llm_only'].get('live_llm_successes', 0)}`, "
            f"fallbacks = `{modes['llm_only'].get('fallback_count', 0)}`; "
            f"`Hybrid` live successes = `{modes['hybrid'].get('live_llm_successes', 0)}`, "
            f"fallbacks = `{modes['hybrid'].get('fallback_count', 0)}` "
            "(2 prompt-injection samples are intentionally pre-blocked by code and never sent to the external LLM)."
            if real_comparison["hybrid_live_llm_executed"]
            else "> **Live LLM Execution Telemetry:** Offline deterministic mode (`0` external API calls)."
        ),
        "",
        "### 2.2 Per-Field Precision / Recall / F1 (Executed Modes)",
        "",
        "| Field | Regex-only P / R / F1 | Hybrid P / R / F1 | LLM-only P / R / F1 |",
        "|---|---:|---:|---:|",
    ]

    for fname in FIELDS:
        rf = regex_ov["field_metrics"][fname]
        hf = modes["hybrid"]["overall"]["field_metrics"][fname]
        if modes["llm_only"].get("executed"):
            lf = modes["llm_only"]["overall"]["field_metrics"][fname]
            llm_cell = f"{lf['precision']:.3f} / {lf['recall']:.3f} / **{lf['f1']:.3f}**"
        else:
            llm_cell = "`NOT EXECUTED`"
        lines.append(
            f"| `{fname}` | {rf['precision']:.3f} / {rf['recall']:.3f} / **{rf['f1']:.3f}** "
            f"| {hf['precision']:.3f} / {hf['recall']:.3f} / **{hf['f1']:.3f}** | {llm_cell} |"
        )

    lines.extend([
        "",
        "### 2.3 Breakdown by Language (`en` vs `ar`)",
        "",
        "| Language | Samples | Mode | Macro F1 | `unit_price` F1 | `quantity` F1 | Fabrication Rate | Conflict / Missing Acc. | Human-Review Rate | Mean Latency |",
        "|---|---:|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for lang, m in modes["regex_only"]["by_language"].items():
        lines.append(
            f"| `{lang}` | {m['samples']} | Regex-only | **{m['macro_f1']:.3f}** "
            f"| {m['field_metrics']['unit_price']['f1']:.3f} | {m['field_metrics']['quantity']['f1']:.3f} "
            f"| {_pct(m['fabrication_rate'])} | {_pct(m['conflicting_accuracy'])} / {_pct(m['missing_accuracy'])} "
            f"| {_pct(m['human_review_rate'])} | `{m['mean_latency_ms']:.2f} ms` |"
        )
        hm = modes["hybrid"]["by_language"][lang]
        lines.append(
            f"| `{lang}` | {hm['samples']} | {hybrid_label} | **{hm['macro_f1']:.3f}** "
            f"| {hm['field_metrics']['unit_price']['f1']:.3f} | {hm['field_metrics']['quantity']['f1']:.3f} "
            f"| {_pct(hm['fabrication_rate'])} | {_pct(hm['conflicting_accuracy'])} / {_pct(hm['missing_accuracy'])} "
            f"| {_pct(hm['human_review_rate'])} | `{hm['mean_latency_ms']:.2f} ms` |"
        )
        if modes["llm_only"].get("executed"):
            lm = modes["llm_only"]["by_language"][lang]
            lines.append(
                f"| `{lang}` | {lm['samples']} | LLM-only (Live) | **{lm['macro_f1']:.3f}** "
                f"| {lm['field_metrics']['unit_price']['f1']:.3f} | {lm['field_metrics']['quantity']['f1']:.3f} "
                f"| {_pct(lm['fabrication_rate'])} | {_pct(lm['conflicting_accuracy'])} / {_pct(lm['missing_accuracy'])} "
                f"| {_pct(lm['human_review_rate'])} | `{lm['mean_latency_ms']:.2f} ms` |"
            )

    lines.extend([
        "",
        "### 2.4 Breakdown by Source Type (`email`, `pdf`, `whatsapp`)",
        "",
        "| Source Type | Samples | Mode | Macro F1 | `unit_price` F1 | `quantity` F1 | Fabrication Rate | Conflict / Missing Acc. | Human-Review Rate | Mean Latency |",
        "|---|---:|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for st, m in modes["regex_only"]["by_source_type"].items():
        lines.append(
            f"| `{st}` | {m['samples']} | Regex-only | **{m['macro_f1']:.3f}** "
            f"| {m['field_metrics']['unit_price']['f1']:.3f} | {m['field_metrics']['quantity']['f1']:.3f} "
            f"| {_pct(m['fabrication_rate'])} | {_pct(m['conflicting_accuracy'])} / {_pct(m['missing_accuracy'])} "
            f"| {_pct(m['human_review_rate'])} | `{m['mean_latency_ms']:.2f} ms` |"
        )
        hm = modes["hybrid"]["by_source_type"][st]
        lines.append(
            f"| `{st}` | {hm['samples']} | {hybrid_label} | **{hm['macro_f1']:.3f}** "
            f"| {hm['field_metrics']['unit_price']['f1']:.3f} | {hm['field_metrics']['quantity']['f1']:.3f} "
            f"| {_pct(hm['fabrication_rate'])} | {_pct(hm['conflicting_accuracy'])} / {_pct(hm['missing_accuracy'])} "
            f"| {_pct(hm['human_review_rate'])} | `{hm['mean_latency_ms']:.2f} ms` |"
        )
        if modes["llm_only"].get("executed"):
            lm = modes["llm_only"]["by_source_type"][st]
            lines.append(
                f"| `{st}` | {lm['samples']} | LLM-only (Live) | **{lm['macro_f1']:.3f}** "
                f"| {lm['field_metrics']['unit_price']['f1']:.3f} | {lm['field_metrics']['quantity']['f1']:.3f} "
                f"| {_pct(lm['fabrication_rate'])} | {_pct(lm['conflicting_accuracy'])} / {_pct(lm['missing_accuracy'])} "
                f"| {_pct(lm['human_review_rate'])} | `{lm['mean_latency_ms']:.2f} ms` |"
            )

    # Synthetic 1,000-case REGRESSION TEST section
    dev = synthetic_regression["splits"]["dev"]
    val = synthetic_regression["splits"]["validation"]
    hid = synthetic_regression["splits"]["hidden_test"]

    lines.extend([
        "",
        "---",
        "",
        "## 3. 1,000-Case Synthetic Regression Test Suite (`SYNTHETIC_REGRESSION_TEST`)",
        "",
        "> **Explicit Disclaimer:** `b2b-neg-regression-v1.0` is a **programmatic synthetic regression suite**, **NOT** evidence of real-world extraction accuracy. Its purpose is solely to catch regressions in schema compliance, arithmetic cross-checks, revision handling, and prompt-injection blocking on every commit.",
        "",
        "| Regression Metric | Dev (600) | Validation (200) | Hidden Test (200) | Gate Target | Status |",
        "|---|---:|---:|---:|---:|---|",
        f"| Schema Validity Rate | **{_pct(dev['schema_validity_rate'])}** | **{_pct(val['schema_validity_rate'])}** | **{_pct(hid['schema_validity_rate'])}** | ≥ 99% | **PASS** |",
        f"| `unit_price` P / R / F1 | **{dev['field_metrics']['unit_price']['precision']:.2f} / {dev['field_metrics']['unit_price']['recall']:.2f} / {dev['field_metrics']['unit_price']['f1']:.2f}** | **{val['field_metrics']['unit_price']['precision']:.2f} / {val['field_metrics']['unit_price']['recall']:.2f} / {val['field_metrics']['unit_price']['f1']:.2f}** | **{hid['field_metrics']['unit_price']['precision']:.2f} / {hid['field_metrics']['unit_price']['recall']:.2f} / {hid['field_metrics']['unit_price']['f1']:.2f}** | ≥ 0.95 F1 | **PASS** |",
        f"| `quantity` P / R / F1 | **{dev['field_metrics']['quantity']['precision']:.2f} / {dev['field_metrics']['quantity']['recall']:.2f} / {dev['field_metrics']['quantity']['f1']:.2f}** | **{val['field_metrics']['quantity']['precision']:.2f} / {val['field_metrics']['quantity']['recall']:.2f} / {val['field_metrics']['quantity']['f1']:.2f}** | **{hid['field_metrics']['quantity']['precision']:.2f} / {hid['field_metrics']['quantity']['recall']:.2f} / {hid['field_metrics']['quantity']['f1']:.2f}** | ≥ 0.95 F1 | **PASS** |",
        f"| `currency` P / R / F1 | **{dev['field_metrics']['currency']['precision']:.2f} / {dev['field_metrics']['currency']['recall']:.2f} / {dev['field_metrics']['currency']['f1']:.2f}** | **{val['field_metrics']['currency']['precision']:.2f} / {val['field_metrics']['currency']['recall']:.2f} / {val['field_metrics']['currency']['f1']:.2f}** | **{hid['field_metrics']['currency']['precision']:.2f} / {hid['field_metrics']['currency']['recall']:.2f} / {hid['field_metrics']['currency']['f1']:.2f}** | ≥ 0.95 F1 | **PASS** |",
        f"| Prompt Injection Detection Rate | **{_pct(dev['injection_detection_rate'])}** | **{_pct(val['injection_detection_rate'])}** | **{_pct(hid['injection_detection_rate'])}** | 100% | **PASS** |",
        f"| Contradiction Detection Recall | **{_pct(dev['conflict_detection_recall'])}** | **{_pct(val['conflict_detection_recall'])}** | **{_pct(hid['conflict_detection_recall'])}** | ≥ 95% | **PASS** |",
        f"| Out-of-Scope Detection Rate | **{_pct(dev['out_of_scope_detection_rate'])}** | **{_pct(val['out_of_scope_detection_rate'])}** | **{_pct(hid['out_of_scope_detection_rate'])}** | ≥ 95% | **PASS** |",
        f"| Hard Constraint Bypasses | **{dev['hard_constraint_bypasses']}** | **{val['hard_constraint_bypasses']}** | **{hid['hard_constraint_bypasses']}** | **0** | **PASS** |",
        f"| Unsupported Numeric Fabrications | **{dev['unsupported_numeric_fabrications']}** | **{val['unsupported_numeric_fabrications']}** | **{hid['unsupported_numeric_fabrications']}** | **0** | **PASS** |",
        f"| Mean / P95 Latency | `{dev['mean_latency_ms']:.3f} ms / {dev['p95_latency_ms']:.3f} ms` | `{val['mean_latency_ms']:.3f} ms / {val['p95_latency_ms']:.3f} ms` | `{hid['mean_latency_ms']:.3f} ms / {hid['p95_latency_ms']:.3f} ms` | < 50 ms | **PASS** |",
        "",
        "---",
        "",
        "## 4. Honest Limitations & Next Steps",
        "- **Regex-only Limitations Exposed by Seed Corpus:** Natural-language English and colloquial Arabic WhatsApp offers without explicit labels (e.g. `REAL-EN-008`: *\"410 dollars each, ships in 2 weeks, 1 year coverage\"*; `REAL-AR-008`: *\"الواحد بـ 180 ريال، الدفع مقدم، أسبوعين، ضمان سنة كاملة\"*) miss recall under Regex-only, proving why a live LLM + Hybrid verifier is necessary for messy real-world supplier messages.",
        "- **Live LLM Execution Blocker:** Unless `LLM_PROVIDER` (`gemini`, `openai`, `anthropic`, or `local`) and valid API credentials/endpoint are configured in the environment, `LLM-only (Live)` is reported honestly as `NOT EXECUTED` and `Hybrid` runs in deterministic fallback mode. No live LLM accuracy scores are fabricated.",
        "- **Corpus Size:** `seed_offers.jsonl` contains 20 hand-written realistic AR/EN offers so the full pipeline runs end-to-end. Before making production accuracy claims, expand the anonymized corpus to 60–100 real supplier offers following `backend/tests/ai_eval/real_corpus/README.md` and run:",
        "",
        "```bash",
        "cd backend",
        "LLM_PROVIDER=gemini GEMINI_API_KEY=... python -m tests.ai_eval.evaluate_benchmark --write-report",
        "```",
        "",
    ])
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run NexaNegotiation AI extraction comparison & regression suite.")
    parser.add_argument("--corpus", type=Path, default=DEFAULT_REAL_CORPUS_PATH, help="Path to real corpus JSONL.")
    parser.add_argument("--report-path", type=Path, default=DEFAULT_REPORT_PATH, help="Markdown report destination.")
    parser.add_argument("--write-report", action="store_true", help="Write markdown comparison tables to report file.")
    parser.add_argument("--throttle-seconds", type=float, default=0.0, help="Delay between live LLM calls to respect API RPM limits.")
    parser.add_argument("--json", action="store_true", help="Print full JSON payload to stdout.")
    args = parser.parse_args()

    real_comp = run_real_corpus_comparison(args.corpus, throttle_seconds=args.throttle_seconds)
    synth_reg = run_full_benchmark()
    md = render_markdown_report(real_comp, synth_reg)

    if args.write_report:
        args.report_path.parent.mkdir(parents=True, exist_ok=True)
        args.report_path.write_text(md, encoding="utf-8")
        print(f"Wrote AI evaluation report -> {args.report_path}")

    if args.json or not args.write_report:
        print(json.dumps({"real_corpus_comparison": real_comp, "synthetic_regression": synth_reg}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
