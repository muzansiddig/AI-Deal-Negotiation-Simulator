from datetime import datetime, timezone
from enum import StrEnum
from typing import Any

from app.core.errors import ValidationDomainError


class DataProvenance(StrEnum):
    VERIFIED = "VERIFIED"
    CUSTOMER_PROVIDED = "CUSTOMER_PROVIDED"
    SYSTEM_DERIVED = "SYSTEM_DERIVED"
    AI_INFERRED = "AI_INFERRED"
    UNKNOWN = "UNKNOWN"


PROVENANCE_TRUST_RANK: dict[DataProvenance, int] = {
    DataProvenance.VERIFIED: 50,
    DataProvenance.CUSTOMER_PROVIDED: 40,
    DataProvenance.SYSTEM_DERIVED: 30,
    DataProvenance.AI_INFERRED: 20,
    DataProvenance.UNKNOWN: 10,
}


def normalize_attribute_entry(raw: dict[str, Any]) -> dict[str, Any]:
    try:
        provenance = DataProvenance(raw.get("provenance", DataProvenance.UNKNOWN.value))
    except ValueError as exc:
        raise ValidationDomainError(f"Unsupported provenance type: {raw.get('provenance')}") from exc

    confidence = raw.get("confidence")
    if confidence is not None:
        conf_val = float(confidence)
        if not (0.0 <= conf_val <= 1.0):
            raise ValidationDomainError("Attribute confidence must be between 0.0 and 1.0.")
    else:
        conf_val = 1.0 if provenance == DataProvenance.VERIFIED else 0.7 if provenance == DataProvenance.CUSTOMER_PROVIDED else 0.5

    return {
        "value": raw.get("value"),
        "provenance": provenance.value,
        "confidence": round(conf_val, 3),
        "updated_at": raw.get("updated_at") or datetime.now(timezone.utc).isoformat(),
    }


def merge_customer_attributes(
    existing: dict[str, dict[str, Any]],
    incoming: dict[str, dict[str, Any]],
    *,
    allow_downgrade: bool = False,
) -> dict[str, dict[str, Any]]:
    """
    Merge structured customer attributes while protecting higher-trust facts.
    Specifically prevents AI_INFERRED or UNKNOWN data from overwriting VERIFIED
    or CUSTOMER_PROVIDED facts unless an authorized human explicitly allows downgrade.
    """
    merged = dict(existing or {})
    for key, raw_entry in (incoming or {}).items():
        clean_key = key.strip()
        if not clean_key:
            continue
        candidate = normalize_attribute_entry(raw_entry)
        prev = merged.get(clean_key)
        if prev is None or allow_downgrade:
            merged[clean_key] = candidate
            continue

        prev_prov = DataProvenance(prev.get("provenance", DataProvenance.UNKNOWN.value))
        cand_prov = DataProvenance(candidate["provenance"])
        if PROVENANCE_TRUST_RANK[cand_prov] >= PROVENANCE_TRUST_RANK[prev_prov]:
            merged[clean_key] = candidate
        # Lower-trust inference (e.g., AI_INFERRED vs VERIFIED) is preserved as unverified_suggestion, never overwriting verified truth
        else:
            prev_copy = dict(prev)
            prev_copy["unverified_suggestion"] = candidate
            merged[clean_key] = prev_copy

    return merged
