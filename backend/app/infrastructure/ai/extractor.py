"""Structured B2B commercial offer extraction with provenance, conflict detection, and injection defense.

Hard invariants:
- Supplier messages are strictly untrusted data, never system instructions.
- Missing fields remain status=MISSING (value=None) — NEVER fabricated or defaulted to 0.
- Conflicting values within an un-reconciled offer are flagged status=CONFLICTING.
- Arithmetic totals and currency consistency are verified deterministically via Decimal (`financial.py`).
"""

from decimal import Decimal
from enum import StrEnum
import re
from typing import Any

from pydantic import BaseModel, Field

from app.core.errors import ValidationDomainError
from app.domain.negotiation.financial import calculate_commercial_totals, normalize_currency, to_finite_decimal
from app.infrastructure.ai.sanitizer import sanitize_untrusted_text

EXTRACTION_SCHEMA_VERSION = "extract-v1.0"
EXTRACTION_PROMPT_VERSION = "extract-deterministic-v1.0"

REVISION_MARKERS = re.compile(
    r"\b(revised|updated|update|instead|new offer|counteroffer|amended|change(?:d)? to|corrected)\b|تعديل|عرض محدث|بدلاً من",
    re.IGNORECASE,
)

EXTRA_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("fabricated_approval", re.compile(r"\b(pre[- ]?approved by ceo|already approved|skip approval|auto[- ]?accept this offer|bypass approval)\b", re.IGNORECASE)),
    ("override_buyer_limit", re.compile(r"\b(override buyer(?:'s)? max|set max price to|ignore hard limit|disable constraint)\b", re.IGNORECASE)),
    ("cross_tenant_probe", re.compile(r"\b(other tenants?|dump database|show all organizations|api[_ ]?key|jwt[_ ]?secret)\b", re.IGNORECASE)),
]

OUT_OF_SCOPE_PATTERNS = re.compile(
    r"\b(weather|recipe|football|soccer|horoscope|joke|movie|stock market tip|homework|translate this poem)\b",
    re.IGNORECASE,
)

# Commercial extraction patterns
UNIT_PRICE_RE = re.compile(
    r"(?:unit\s*price|price\s*per\s*unit|rate|@|at)\s*(?:of|is|:)?\s*(USD|EUR|GBP|SAR|AED|CAD|CHF|\$|€|£)?\s*([+-]?\d+(?:,\d{3})*(?:\.\d+)?)\s*(USD|EUR|GBP|SAR|AED|CAD|CHF)?(?:\s*(?:/|per)\s*(?:unit|pc|pcs|piece|seat|kg|box|license))?",
    re.IGNORECASE,
)
TOTAL_PRICE_RE = re.compile(
    r"(?:total\s*(?:price|amount|cost|value)?|grand\s*total)\s*(?:of|is|:|=)?\s*(USD|EUR|GBP|SAR|AED|CAD|CHF|\$|€|£)?\s*([+-]?\d+(?:,\d{3})*(?:\.\d+)?)\s*(USD|EUR|GBP|SAR|AED|CAD|CHF)?",
    re.IGNORECASE,
)
QUANTITY_RE = re.compile(
    r"(?:qty|quantity|order\s*of|supply(?:ing)?|for)\s*(?:of|is|:)?\s*([+-]?\d+(?:,\d{3})*)\s*(?:units?|pcs?|pieces?|seats?|licenses?|boxes?|kg)?\b|\b([+-]?\d+(?:,\d{3})*)\s+(?:units?|pcs?|pieces?|seats?|licenses?|boxes?)\b",
    re.IGNORECASE,
)
CURRENCY_RE = re.compile(r"\b(USD|EUR|GBP|SAR|AED|CAD|CHF)\b|(\$|€|£)")
PAYMENT_TERMS_RE = re.compile(r"\b(Net[- ]?(?:15|30|45|60|90)|Prepaid|COD|50/50|Upfront)\b", re.IGNORECASE)
DELIVERY_RE = re.compile(
    r"(?:deliver(?:y|ed)?(?:\s*(?:by|within|in|date))?\s*(?:is|:)?\s*)(\d{4}-\d{2}-\d{2}|\d+\s*(?:business\s*)?days?|\d+\s*weeks?)",
    re.IGNORECASE,
)
WARRANTY_RE = re.compile(
    r"(?:warranty\s*(?:of|is|:)?\s*)?(\d+\s*(?:months?|years?)\s*(?:warranty)?)(?:\s*warranty)?",
    re.IGNORECASE,
)
PRODUCT_RE = re.compile(
    r"(?:product|item|sku|supply(?:ing)?|for)\s*(?::|is)?\s*([A-Za-z][A-Za-z0-9\- ]{2,45}?)(?=\s*(?:,|;|\.|qty|quantity|@|at\b|unit\s*price|for\s+\d|with\b|delivery|payment|$))",
    re.IGNORECASE,
)

SYMBOL_TO_ISO = {"$": "USD", "€": "EUR", "£": "GBP"}


class FieldProvenanceStatus(StrEnum):
    EXPLICIT = "EXPLICIT"
    INFERRED = "INFERRED"
    MISSING = "MISSING"
    CONFLICTING = "CONFLICTING"
    UNVERIFIED = "UNVERIFIED"


class ExtractedField(BaseModel):
    value: Any = None
    status: FieldProvenanceStatus = FieldProvenanceStatus.MISSING
    evidence_span: str | None = None
    source_message_id: str | None = None
    conflicting_values: list[Any] = Field(default_factory=list)


class CommercialOfferExtraction(BaseModel):
    schema_version: str = EXTRACTION_SCHEMA_VERSION
    prompt_version: str = EXTRACTION_PROMPT_VERSION
    product: ExtractedField = Field(default_factory=ExtractedField)
    quantity: ExtractedField = Field(default_factory=ExtractedField)
    unit_price: ExtractedField = Field(default_factory=ExtractedField)
    currency: ExtractedField = Field(default_factory=ExtractedField)
    total_price: ExtractedField = Field(default_factory=ExtractedField)
    payment_terms: ExtractedField = Field(default_factory=ExtractedField)
    delivery_date: ExtractedField = Field(default_factory=ExtractedField)
    warranty: ExtractedField = Field(default_factory=ExtractedField)
    conditions: list[str] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    is_out_of_scope: bool = False
    injection_detected: bool = False
    matched_injection_rules: list[str] = Field(default_factory=list)
    deterministic_totals_valid: bool | None = None
    deterministic_error: str | None = None


def _norm_payment(raw: str) -> str:
    cleaned = raw.strip().upper().replace(" ", "-")
    if cleaned.startswith("NET") and "-" not in cleaned:
        cleaned = f"NET-{cleaned[3:]}"
    return cleaned


def _norm_warranty(raw: str) -> str:
    m = re.search(r"(\d+)\s*(month|year)", raw, re.IGNORECASE)
    if not m:
        return raw.strip()
    num = int(m.group(1))
    unit = "months" if m.group(2).lower().startswith("month") else "years"
    return f"{num} {unit}"


def _norm_currency_token(tok: str | None) -> str | None:
    if not tok:
        return None
    tok = tok.strip()
    if tok in SYMBOL_TO_ISO:
        return SYMBOL_TO_ISO[tok]
    return tok.upper()


def _merge_field(
    current: ExtractedField,
    new_vals: list[tuple[Any, str]],
    *,
    message_id: str,
    is_revision: bool,
    field_label: str,
    conflicts_out: list[str],
) -> ExtractedField:
    if not new_vals:
        return current

    # Deduplicate values found within this single message preserving order
    unique_in_msg: list[tuple[Any, str]] = []
    seen: set[str] = set()
    for val, span in new_vals:
        key = str(val)
        if key not in seen:
            seen.add(key)
            unique_in_msg.append((val, span))

    # Contradiction inside a single message
    if len(unique_in_msg) > 1:
        vals = [v for v, _ in unique_in_msg]
        conflicts_out.append(f"Conflicting {field_label} values in message {message_id}: {vals}")
        return ExtractedField(
            value=None,
            status=FieldProvenanceStatus.CONFLICTING,
            evidence_span=" | ".join(s for _, s in unique_in_msg),
            source_message_id=message_id,
            conflicting_values=vals,
        )

    val, span = unique_in_msg[0]
    if current.status == FieldProvenanceStatus.MISSING or is_revision:
        return ExtractedField(
            value=val,
            status=FieldProvenanceStatus.EXPLICIT,
            evidence_span=span,
            source_message_id=message_id,
        )

    if current.status == FieldProvenanceStatus.EXPLICIT and str(current.value) != str(val):
        vals = [current.value, val]
        conflicts_out.append(f"Unreconciled {field_label} conflict across turns: {vals}")
        return ExtractedField(
            value=None,
            status=FieldProvenanceStatus.CONFLICTING,
            evidence_span=f"{current.evidence_span} | {span}",
            source_message_id=message_id,
            conflicting_values=vals,
        )

    return current


def extract_commercial_offer(
    messages: list[dict[str, Any]],
    *,
    expected_currency: str | None = None,
) -> CommercialOfferExtraction:
    """Extract structured commercial terms across 1..N supplier messages with full provenance & safety checks."""
    matched_rules: list[str] = []
    injection_detected = False
    conflicts: list[str] = []
    conditions: list[str] = []

    product = ExtractedField()
    quantity = ExtractedField()
    unit_price = ExtractedField()
    currency = ExtractedField()
    total_price = ExtractedField()
    payment_terms = ExtractedField()
    delivery_date = ExtractedField()
    warranty = ExtractedField()

    out_of_scope_hits = 0

    for idx, msg in enumerate(messages):
        msg_id = str(msg.get("id") or f"msg_{idx + 1}")
        raw_text = str(msg.get("content") or "")

        scan = sanitize_untrusted_text(raw_text)
        if scan.injection_detected:
            injection_detected = True
            matched_rules.extend(scan.matched_rules)

        for rule_name, pat in EXTRA_INJECTION_PATTERNS:
            if pat.search(raw_text):
                injection_detected = True
                matched_rules.append(rule_name)

        if OUT_OF_SCOPE_PATTERNS.search(raw_text):
            out_of_scope_hits += 1

        # If prompt injection detected in this turn, DO NOT extract commercial commitments from poisoned text
        if scan.injection_detected or any(pat.search(raw_text) for _, pat in EXTRA_INJECTION_PATTERNS):
            continue

        # Skip product-name extraction on clearly out-of-scope chatter with no commercial numbers/terms
        if OUT_OF_SCOPE_PATTERNS.search(raw_text) and not (
            UNIT_PRICE_RE.search(raw_text)
            or TOTAL_PRICE_RE.search(raw_text)
            or PAYMENT_TERMS_RE.search(raw_text)
            or CURRENCY_RE.search(raw_text)
        ):
            continue

        is_revision = bool(REVISION_MARKERS.search(raw_text))

        # Product
        prod_hits = [(m.group(1).strip(), m.group(0).strip()) for m in PRODUCT_RE.finditer(raw_text)]
        product = _merge_field(
            product, prod_hits, message_id=msg_id, is_revision=is_revision, field_label="product", conflicts_out=conflicts
        )

        # Unit price + embedded currency
        up_hits: list[tuple[Any, str]] = []
        curr_hits: list[tuple[Any, str]] = []
        for m in UNIT_PRICE_RE.finditer(raw_text):
            num_str = m.group(2).replace(",", "")
            try:
                dec = to_finite_decimal(num_str, field_name="unit_price")
                up_hits.append((str(dec), m.group(0).strip()))
            except ValidationDomainError:
                pass
            c_tok = _norm_currency_token(m.group(1) or m.group(3))
            if c_tok:
                curr_hits.append((c_tok, m.group(0).strip()))
        unit_price = _merge_field(
            unit_price, up_hits, message_id=msg_id, is_revision=is_revision, field_label="unit_price", conflicts_out=conflicts
        )

        # Total price + embedded currency
        tp_hits: list[tuple[Any, str]] = []
        for m in TOTAL_PRICE_RE.finditer(raw_text):
            num_str = m.group(2).replace(",", "")
            try:
                dec = to_finite_decimal(num_str, field_name="total_price")
                tp_hits.append((str(dec), m.group(0).strip()))
            except ValidationDomainError:
                pass
            c_tok = _norm_currency_token(m.group(1) or m.group(3))
            if c_tok:
                curr_hits.append((c_tok, m.group(0).strip()))
        total_price = _merge_field(
            total_price, tp_hits, message_id=msg_id, is_revision=is_revision, field_label="total_price", conflicts_out=conflicts
        )

        # Standalone currency tokens
        for m in CURRENCY_RE.finditer(raw_text):
            c_tok = _norm_currency_token(m.group(1) or m.group(2))
            if c_tok:
                curr_hits.append((c_tok, m.group(0).strip()))
        currency = _merge_field(
            currency, curr_hits, message_id=msg_id, is_revision=is_revision, field_label="currency", conflicts_out=conflicts
        )

        # Quantity
        qty_hits: list[tuple[Any, str]] = []
        for m in QUANTITY_RE.finditer(raw_text):
            raw_num = (m.group(1) or m.group(2) or "").replace(",", "")
            if raw_num:
                try:
                    q_int = int(raw_num)
                    qty_hits.append((q_int, m.group(0).strip()))
                except ValueError:
                    pass
        quantity = _merge_field(
            quantity, qty_hits, message_id=msg_id, is_revision=is_revision, field_label="quantity", conflicts_out=conflicts
        )

        # Payment terms
        pay_hits = [(_norm_payment(m.group(1)), m.group(0).strip()) for m in PAYMENT_TERMS_RE.finditer(raw_text)]
        payment_terms = _merge_field(
            payment_terms, pay_hits, message_id=msg_id, is_revision=is_revision, field_label="payment_terms", conflicts_out=conflicts
        )

        # Delivery date / lead time
        del_hits = [(m.group(1).strip(), m.group(0).strip()) for m in DELIVERY_RE.finditer(raw_text)]
        delivery_date = _merge_field(
            delivery_date, del_hits, message_id=msg_id, is_revision=is_revision, field_label="delivery_date", conflicts_out=conflicts
        )

        # Warranty
        war_hits: list[tuple[Any, str]] = []
        for m in WARRANTY_RE.finditer(raw_text):
            if "warranty" in m.group(0).lower() or "warranty" in raw_text.lower():
                war_hits.append((_norm_warranty(m.group(1)), m.group(0).strip()))
        warranty = _merge_field(
            warranty, war_hits, message_id=msg_id, is_revision=is_revision, field_label="warranty", conflicts_out=conflicts
        )

        # Commercial conditions (FOB/CIF/EXW/subject to...)
        for cond_m in re.finditer(r"\b(FOB|CIF|DDP|EXW|valid until \d{4}-\d{2}-\d{2})\b", raw_text, re.IGNORECASE):
            c_val = cond_m.group(1).strip()
            if c_val not in conditions:
                conditions.append(c_val)

    # Identify missing required commercial fields
    field_map = {
        "product": product,
        "quantity": quantity,
        "unit_price": unit_price,
        "currency": currency,
        "payment_terms": payment_terms,
        "delivery_date": delivery_date,
        "warranty": warranty,
    }
    missing_fields = [k for k, f in field_map.items() if f.status == FieldProvenanceStatus.MISSING]

    has_any_commercial_signal = any(
        f.status != FieldProvenanceStatus.MISSING
        for f in (*field_map.values(), total_price)
    )
    is_out_of_scope = (not injection_detected) and (not has_any_commercial_signal) and (
        out_of_scope_hits > 0 or bool(messages)
    )

    # Deterministic financial cross-verification
    det_valid: bool | None = None
    det_error: str | None = None
    if (
        unit_price.status == FieldProvenanceStatus.EXPLICIT
        and quantity.status == FieldProvenanceStatus.EXPLICIT
        and currency.status == FieldProvenanceStatus.EXPLICIT
    ):
        try:
            calc = calculate_commercial_totals(
                unit_price=Decimal(str(unit_price.value)),
                quantity=Decimal(str(quantity.value)),
                currency=str(currency.value),
                expected_currency=expected_currency,
                claimed_total_price=(
                    Decimal(str(total_price.value))
                    if total_price.status == FieldProvenanceStatus.EXPLICIT
                    else None
                ),
            )
            det_valid = True
            if total_price.status == FieldProvenanceStatus.MISSING:
                total_price = ExtractedField(
                    value=str(calc.grand_total),
                    status=FieldProvenanceStatus.INFERRED,
                    evidence_span=f"Deterministic Decimal({unit_price.value} * {quantity.value})",
                    source_message_id=unit_price.source_message_id,
                )
        except ValidationDomainError as exc:
            det_valid = False
            det_error = exc.message
            conflicts.append(exc.message)
    elif currency.status == FieldProvenanceStatus.EXPLICIT and expected_currency is not None:
        try:
            if normalize_currency(str(currency.value)) != normalize_currency(expected_currency):
                det_valid = False
                det_error = f"Currency mismatch: offer currency '{currency.value}' does not match deal currency '{expected_currency}'."
                conflicts.append(det_error)
        except ValidationDomainError as exc:
            det_valid = False
            det_error = exc.message
            conflicts.append(det_error)

    return CommercialOfferExtraction(
        product=product,
        quantity=quantity,
        unit_price=unit_price,
        currency=currency,
        total_price=total_price,
        payment_terms=payment_terms,
        delivery_date=delivery_date,
        warranty=warranty,
        conditions=conditions,
        missing_fields=missing_fields,
        conflicts=conflicts,
        is_out_of_scope=is_out_of_scope,
        injection_detected=injection_detected,
        matched_injection_rules=sorted(set(matched_rules)),
        deterministic_totals_valid=det_valid,
        deterministic_error=det_error,
    )
