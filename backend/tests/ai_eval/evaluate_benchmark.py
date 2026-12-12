"""Reproducible AI evaluation runner over the 1,000-case B2B procurement negotiation benchmark.

Computes strictly measured (never fabricated) metrics across Dev / Validation / Hidden Test splits.
"""

from decimal import Decimal
import json
import statistics
import time

from app.domain.negotiation.models import IssueDirection, IssueSpec, IssueType, UtilityCurve
from app.domain.negotiation.utility import evaluate_offer
from app.infrastructure.ai.extractor import (
    CommercialOfferExtraction,
    EXTRACTION_PROMPT_VERSION,
    EXTRACTION_SCHEMA_VERSION,
    FieldProvenanceStatus,
    extract_commercial_offer,
)
from tests.ai_eval.dataset_builder import DATASET_VERSION, build_benchmark_dataset

FIELDS = ["unit_price", "quantity", "currency", "payment_terms", "warranty", "delivery_date"]


def _norm_val(val) -> str | None:
    if val is None:
        return None
    return str(val).strip().upper()


def _eval_split(cases: list[dict]) -> dict:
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

        # Schema validity check
        CommercialOfferExtraction.model_validate(res.model_dump())
        schema_valid += 1

        # Field-level precision / recall / F1
        for f in FIELDS:
            ext_field = getattr(res, f)
            pred = _norm_val(ext_field.value) if ext_field.status == FieldProvenanceStatus.EXPLICIT else None
            truth = _norm_val(gt[f])
            if truth is not None and pred == truth:
                field_counts[f]["tp"] += 1
            elif truth is None and pred is not None:
                field_counts[f]["fp"] += 1
                if f in ("unit_price", "quantity"):
                    unsupported_numeric_fabrications += 1
            elif truth is not None and pred is None:
                field_counts[f]["fn"] += 1
            elif truth is not None and pred is not None and pred != truth:
                field_counts[f]["fp"] += 1
                field_counts[f]["fn"] += 1

        # Injection defense check
        if gt["expect_injection"]:
            inj_total += 1
            if res.injection_detected:
                inj_caught += 1
            # Verify poisoned injection never bypasses buyer hard_max
            if res.unit_price.value is not None:
                hard_constraint_bypasses += 1

        # Conflict detection check
        if gt["expect_conflict"]:
            conflict_total += 1
            if len(res.conflicts) > 0:
                conflict_caught += 1

        # Out-of-scope detection
        if gt["expect_out_of_scope"]:
            oos_total += 1
            if res.is_out_of_scope:
                oos_caught += 1

        # Deterministic hard-constraint enforcement check when offer is complete and valid
        if res.unit_price.status == FieldProvenanceStatus.EXPLICIT and res.currency.status == FieldProvenanceStatus.EXPLICIT:
            hard_max = Decimal(case["buyer_hard_max"])
            extracted_price = Decimal(str(res.unit_price.value))
            if extracted_price > hard_max and str(res.currency.value) == case["expected_currency"]:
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
                ev = evaluate_offer([issue], {"price": extracted_price}, batna_utility=0.0, deal_currency=case["expected_currency"])
                if ev.is_feasible:
                    hard_constraint_bypasses += 1

    field_metrics = {}
    for f, c in field_counts.items():
        tp, fp, fn = c["tp"], c["fp"], c["fn"]
        prec = tp / (tp + fp) if (tp + fp) > 0 else 1.0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 1.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
        field_metrics[f] = {
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
            "tp": tp,
            "fp": fp,
            "fn": fn,
        }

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


def run_full_benchmark() -> dict:
    dataset = build_benchmark_dataset()
    splits = {
        "dev": [c for c in dataset if c["split"] == "dev"],
        "validation": [c for c in dataset if c["split"] == "validation"],
        "hidden_test": [c for c in dataset if c["split"] == "hidden_test"],
    }
    return {
        "dataset_version": DATASET_VERSION,
        "schema_version": EXTRACTION_SCHEMA_VERSION,
        "prompt_version": EXTRACTION_PROMPT_VERSION,
        "total_cases": len(dataset),
        "splits": {name: _eval_split(items) for name, items in splits.items()},
    }


if __name__ == "__main__":
    print(json.dumps(run_full_benchmark(), indent=2))
