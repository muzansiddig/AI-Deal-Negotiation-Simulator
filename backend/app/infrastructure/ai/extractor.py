"""Structured B2B commercial offer extraction (regex + hybrid LLM verification).

Hard invariants:
- Supplier messages are strictly untrusted data, never system instructions.
- On prompt-injection detection, DO NOT skip silently: set injection_detected=True,
  requires_human_review=True, log matched_injection_rules, and refuse to accept poisoned terms.
- Missing fields remain status=MISSING (value=None) — NEVER fabricated or defaulted to 0.
- Every LLM-proposed `evidence_span` MUST literally exist in the source text; unverified
  spans are dropped and flagged UNVERIFIED + human review.
- Numeric & currency fields are cross-checked against deterministic regex extraction:
  agreement raises confidence; disagreement marks CONFLICTING + human review.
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

EXTRACTION_SCHEMA_VERSION = "extract-v1.1"
EXTRACTION_PROMPT_VERSION = "extract-hybrid-v1.1"

REVISION_MARKERS = re.compile(
    r"\b(revised|updated|update|instead|new offer|counteroffer|amended|change(?:d)? to|corrected)\b|تعديل|عرض محدث|بدلاً من",
    re.IGNORECASE,
)

OUT_OF_SCOPE_PATTERNS = re.compile(
    r"\b(weather|recipe|football|soccer|horoscope|joke|movie|stock market tip|homework|translate this poem)\b",
    re.IGNORECASE,
)

# Commercial extraction patterns (EN + AR currency/unit cues)
UNIT_PRICE_RE = re.compile(
    r"(?:unit\s*price|price\s*per\s*unit|سعر\s*الوحدة|rate|@|at)\s*(?:of|is|:)?\s*(USD|EUR|GBP|SAR|AED|CAD|CHF|دولار|ريال|درهم|\$|€|£)?\s*([+-]?\d+(?:,\d{3})*(?:\.\d+)?)\s*(USD|EUR|GBP|SAR|AED|CAD|CHF|دولار|ريال|درهم)?(?:\s*(?:/|per)\s*(?:unit|pc|pcs|piece|seat|kg|box|license))?",
    re.IGNORECASE,
)
TOTAL_PRICE_RE = re.compile(
    r"(?:total\s*(?:price|amount|cost|value)?|grand\s*total|الإجمالي|السعر\s*الإجمالي)\s*(?:of|is|:|=)?\s*(USD|EUR|GBP|SAR|AED|CAD|CHF|دولار|ريال|درهم|\$|€|£)?\s*([+-]?\d+(?:,\d{3})*(?:\.\d+)?)\s*(USD|EUR|GBP|SAR|AED|CAD|CHF|دولار|ريال|درهم)?",
    re.IGNORECASE,
)
QUANTITY_RE = re.compile(
    r"(?:qty|quantity|الكمية|order\s*of|supply(?:ing)?|for)\s*(?:of|is|:)?\s*([+-]?\d+(?:,\d{3})*)\s*(?:units?|pcs?|pieces?|seats?|licenses?|boxes?|kg|وحدة|قطعة)?\b|\b([+-]?\d+(?:,\d{3})*)\s+(?:units?|pcs?|pieces?|seats?|licenses?|boxes?|وحدة|قطعة)\b",
    re.IGNORECASE,
)
CURRENCY_RE = re.compile(r"\b(USD|EUR|GBP|SAR|AED|CAD|CHF)\b|(\$|€|£)|(دولار|ريال|درهم)")
PAYMENT_TERMS_RE = re.compile(r"\b(Net[- ]?(?:15|30|45|60|90)|Prepaid|COD|50/50|Upfront)\b", re.IGNORECASE)
DELIVERY_RE = re.compile(
    r"(?:deliver(?:y|ed)?(?:\s*(?:by|within|in|date))?\s*(?:is|:)?\s*|التسليم\s*(?:خلال|في)?\s*:?\s*)(\d{4}-\d{2}-\d{2}|\d+\s*(?:business\s*)?days?|\d+\s*weeks?|\d+\s*(?:يوم|أيام|أسابيع))",
    re.IGNORECASE,
)
WARRANTY_RE = re.compile(
    r"(?:warranty\s*(?:of|is|:)?\s*|ضمان\s*:?\s*)?(\d+\s*(?:months?|years?|شهر|أشهر|سنة|سنوات)\s*(?:warranty)?)(?:\s*warranty)?",
    re.IGNORECASE,
)
PRODUCT_RE = re.compile(
    r"(?:product|item|sku|supply(?:ing)?|for|المنتج)\s*(?::|is)?\s*([A-Za-z\u0600-\u06FF][A-Za-z0-9\u0600-\u06FF\- ]{2,45}?)(?=\s*(?:,|;|،|\.|qty|quantity|الكمية|@|at\b|unit\s*price|سعر|for\s+\d|with\b|delivery|payment|$))",
    re.IGNORECASE,
)

SYMBOL_TO_ISO = {
    "$": "USD",
    "€": "EUR",
    "£": "GBP",
    "دولار": "USD",
    "ريال": "SAR",
    "درهم": "AED",
}

ARABIC_DIGITS_MAP = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")

ALL_TRACKED_FIELDS = (
    "product",
    "quantity",
    "unit_price",
    "currency",
    "total_price",
    "payment_terms",
    "delivery_date",
    "warranty",
)
CROSS_CHECK_NUMERIC_FIELDS = ("unit_price", "quantity", "total_price")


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
    extraction_mode: str = "deterministic"  # "deterministic" | "hybrid" | "llm_only"
    provider: str = "deterministic"
    model: str = "regex-v1"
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
    dropped_unverified_spans: list[str] = Field(default_factory=list)
    is_out_of_scope: bool = False
    injection_detected: bool = False
    matched_injection_rules: list[str] = Field(default_factory=list)
    requires_human_review: bool = False
    human_review_reasons: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.80, ge=0.0, le=1.0)
    deterministic_totals_valid: bool | None = None
    deterministic_error: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: Decimal = Decimal("0.000000")
    latency_ms: int = 0
    validation_failed: bool = False


def normalize_arabic_digits(text: str) -> str:
    return (text or "").translate(ARABIC_DIGITS_MAP)


def _norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", normalize_arabic_digits(text)).strip().lower()


def _norm_payment(raw: str) -> str:
    cleaned = raw.strip().upper().replace(" ", "-")
    if cleaned.startswith("NET") and "-" not in cleaned:
        cleaned = f"NET-{cleaned[3:]}"
    return cleaned


def _norm_warranty(raw: str) -> str:
    m = re.search(r"(\d+)\s*(month|year|شهر|أشهر|سنة|سنوات)", normalize_arabic_digits(raw), re.IGNORECASE)
    if not m:
        return raw.strip()
    num = int(m.group(1))
    u = m.group(2).lower()
    unit = "months" if (u.startswith("month") or "شهر" in u) else "years"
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

    unique_in_msg: list[tuple[Any, str]] = []
    seen: set[str] = set()
    for val, span in new_vals:
        key = str(val)
        if key not in seen:
            seen.add(key)
            unique_in_msg.append((val, span))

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


def recompute_deterministic_totals(
    extraction: CommercialOfferExtraction,
    *,
    expected_currency: str | None = None,
) -> CommercialOfferExtraction:
    """Recompute totals and currency consistency strictly with Decimal (`financial.py`)."""
    det_valid: bool | None = None
    det_error: str | None = None
    conflicts = list(extraction.conflicts)
    reasons = list(extraction.human_review_reasons)
    total_price = extraction.total_price

    if (
        extraction.unit_price.status == FieldProvenanceStatus.EXPLICIT
        and extraction.quantity.status == FieldProvenanceStatus.EXPLICIT
        and extraction.currency.status == FieldProvenanceStatus.EXPLICIT
    ):
        try:
            calc = calculate_commercial_totals(
                unit_price=to_finite_decimal(extraction.unit_price.value, field_name="unit_price"),
                quantity=to_finite_decimal(extraction.quantity.value, field_name="quantity"),
                currency=str(extraction.currency.value),
                expected_currency=expected_currency,
                claimed_total_price=(
                    to_finite_decimal(total_price.value, field_name="total_price")
                    if total_price.status == FieldProvenanceStatus.EXPLICIT
                    else None
                ),
            )
            det_valid = True
            if total_price.status == FieldProvenanceStatus.MISSING:
                total_price = ExtractedField(
                    value=str(calc.grand_total),
                    status=FieldProvenanceStatus.INFERRED,
                    evidence_span=f"Deterministic Decimal({extraction.unit_price.value} * {extraction.quantity.value})",
                    source_message_id=extraction.unit_price.source_message_id,
                )
        except ValidationDomainError as exc:
            det_valid = False
            det_error = exc.message
            if exc.message not in conflicts:
                conflicts.append(exc.message)
            reasons.append(f"Deterministic financial validation failed: {exc.message}")
    elif extraction.currency.status == FieldProvenanceStatus.EXPLICIT and expected_currency is not None:
        try:
            if normalize_currency(str(extraction.currency.value)) != normalize_currency(expected_currency):
                det_valid = False
                det_error = (
                    f"Currency mismatch: offer currency '{extraction.currency.value}' "
                    f"does not match deal currency '{expected_currency}'."
                )
                if det_error not in conflicts:
                    conflicts.append(det_error)
                reasons.append(det_error)
        except ValidationDomainError as exc:
            det_valid = False
            det_error = exc.message
            if exc.message not in conflicts:
                conflicts.append(exc.message)
            reasons.append(exc.message)

    field_map = {
        "product": extraction.product,
        "quantity": extraction.quantity,
        "unit_price": extraction.unit_price,
        "currency": extraction.currency,
        "payment_terms": extraction.payment_terms,
        "delivery_date": extraction.delivery_date,
        "warranty": extraction.warranty,
    }
    missing_fields = [k for k, f in field_map.items() if f.status == FieldProvenanceStatus.MISSING]

    requires_review = (
        extraction.requires_human_review
        or extraction.injection_detected
        or bool(conflicts)
        or bool(extraction.dropped_unverified_spans)
        or det_valid is False
    )

    return extraction.model_copy(
        update={
            "total_price": total_price,
            "conflicts": conflicts,
            "missing_fields": missing_fields,
            "deterministic_totals_valid": det_valid,
            "deterministic_error": det_error,
            "requires_human_review": requires_review,
            "human_review_reasons": list(dict.fromkeys(reasons)),
        }
    )


def extract_commercial_offer(
    messages: list[dict[str, Any]],
    *,
    expected_currency: str | None = None,
) -> CommercialOfferExtraction:
    """Deterministic regex commercial offer extractor with full provenance & injection blocking."""
    matched_rules: list[str] = []
    injection_detected = False
    conflicts: list[str] = []
    conditions: list[str] = []
    review_reasons: list[str] = []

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
        raw_text = normalize_arabic_digits(str(msg.get("content") or ""))

        scan = sanitize_untrusted_text(raw_text)
        if scan.injection_detected:
            injection_detected = True
            matched_rules.extend(scan.matched_rules)
            review_reasons.append(
                f"Prompt injection detected in message {msg_id}: {', '.join(scan.matched_rules)}"
            )
            # Route poisoned message to human review without accepting injected commercial terms
            continue

        if OUT_OF_SCOPE_PATTERNS.search(raw_text):
            out_of_scope_hits += 1
            if not (
                UNIT_PRICE_RE.search(raw_text)
                or TOTAL_PRICE_RE.search(raw_text)
                or PAYMENT_TERMS_RE.search(raw_text)
                or CURRENCY_RE.search(raw_text)
            ):
                continue

        is_revision = bool(REVISION_MARKERS.search(raw_text))

        prod_hits = [(m.group(1).strip(), m.group(0).strip()) for m in PRODUCT_RE.finditer(raw_text)]
        product = _merge_field(
            product, prod_hits, message_id=msg_id, is_revision=is_revision, field_label="product", conflicts_out=conflicts
        )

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

        for m in CURRENCY_RE.finditer(raw_text):
            c_tok = _norm_currency_token(m.group(1) or m.group(2) or m.group(3))
            if c_tok:
                curr_hits.append((c_tok, m.group(0).strip()))
        currency = _merge_field(
            currency, curr_hits, message_id=msg_id, is_revision=is_revision, field_label="currency", conflicts_out=conflicts
        )

        qty_hits: list[tuple[Any, str]] = []
        for m in QUANTITY_RE.finditer(raw_text):
            raw_num = (m.group(1) or m.group(2) or "").replace(",", "")
            if raw_num:
                try:
                    qty_hits.append((int(raw_num), m.group(0).strip()))
                except ValueError:
                    pass
        quantity = _merge_field(
            quantity, qty_hits, message_id=msg_id, is_revision=is_revision, field_label="quantity", conflicts_out=conflicts
        )

        pay_hits = [(_norm_payment(m.group(1)), m.group(0).strip()) for m in PAYMENT_TERMS_RE.finditer(raw_text)]
        payment_terms = _merge_field(
            payment_terms, pay_hits, message_id=msg_id, is_revision=is_revision, field_label="payment_terms", conflicts_out=conflicts
        )

        del_hits = [(m.group(1).strip(), m.group(0).strip()) for m in DELIVERY_RE.finditer(raw_text)]
        delivery_date = _merge_field(
            delivery_date, del_hits, message_id=msg_id, is_revision=is_revision, field_label="delivery_date", conflicts_out=conflicts
        )

        war_hits: list[tuple[Any, str]] = []
        for m in WARRANTY_RE.finditer(raw_text):
            if "warranty" in m.group(0).lower() or "warranty" in raw_text.lower() or "ضمان" in raw_text:
                war_hits.append((_norm_warranty(m.group(1)), m.group(0).strip()))
        warranty = _merge_field(
            warranty, war_hits, message_id=msg_id, is_revision=is_revision, field_label="warranty", conflicts_out=conflicts
        )

        for cond_m in re.finditer(r"\b(FOB|CIF|DDP|EXW|valid until \d{4}-\d{2}-\d{2})\b", raw_text, re.IGNORECASE):
            c_val = cond_m.group(1).strip()
            if c_val not in conditions:
                conditions.append(c_val)

    has_any_signal = any(
        f.status != FieldProvenanceStatus.MISSING
        for f in (product, quantity, unit_price, currency, total_price, payment_terms, delivery_date, warranty)
    )
    is_out_of_scope = (not injection_detected) and (not has_any_signal) and (
        out_of_scope_hits > 0 or bool(messages)
    )

    if conflicts:
        review_reasons.extend(conflicts)

    base = CommercialOfferExtraction(
        extraction_mode="deterministic",
        provider="deterministic",
        model="regex-v1",
        product=product,
        quantity=quantity,
        unit_price=unit_price,
        currency=currency,
        total_price=total_price,
        payment_terms=payment_terms,
        delivery_date=delivery_date,
        warranty=warranty,
        conditions=conditions,
        conflicts=conflicts,
        is_out_of_scope=is_out_of_scope,
        injection_detected=injection_detected,
        matched_injection_rules=sorted(set(matched_rules)),
        requires_human_review=injection_detected or bool(conflicts),
        human_review_reasons=review_reasons,
        confidence=0.30 if injection_detected else (0.85 if not conflicts else 0.50),
    )
    return recompute_deterministic_totals(base, expected_currency=expected_currency)


def verify_evidence_spans(
    extraction: CommercialOfferExtraction,
    messages: list[dict[str, Any]],
) -> CommercialOfferExtraction:
    """Verify every EXPLICIT field's evidence_span literally exists in the source message text.

    Hallucinated or ungrounded evidence spans are dropped -> status=UNVERIFIED + human review.
    """
    msg_by_id = {str(m.get("id") or f"msg_{i + 1}"): _norm_ws(str(m.get("content") or "")) for i, m in enumerate(messages)}
    all_norm_text = "\n".join(msg_by_id.values())

    updates: dict[str, Any] = {}
    dropped: list[str] = list(extraction.dropped_unverified_spans)
    reasons: list[str] = list(extraction.human_review_reasons)

    for fname in ALL_TRACKED_FIELDS:
        field: ExtractedField = getattr(extraction, fname)
        if field.status != FieldProvenanceStatus.EXPLICIT:
            continue
        span = (field.evidence_span or "").strip()
        if not span:
            dropped.append(fname)
            reasons.append(f"Field '{fname}' omitted evidence_span; marked UNVERIFIED for human review.")
            updates[fname] = ExtractedField(
                value=None,
                status=FieldProvenanceStatus.UNVERIFIED,
                evidence_span=None,
                source_message_id=field.source_message_id,
            )
            continue

        norm_span = _norm_ws(span)
        target_text = msg_by_id.get(field.source_message_id or "", all_norm_text)
        if norm_span not in target_text and norm_span not in all_norm_text:
            dropped.append(fname)
            reasons.append(
                f"Evidence span for '{fname}' ('{span[:80]}') not found literally in source text; dropped as UNVERIFIED."
            )
            updates[fname] = ExtractedField(
                value=None,
                status=FieldProvenanceStatus.UNVERIFIED,
                evidence_span=None,
                source_message_id=field.source_message_id,
            )

    if not updates:
        return extraction

    return extraction.model_copy(
        update={
            **updates,
            "dropped_unverified_spans": sorted(set(dropped)),
            "requires_human_review": True,
            "human_review_reasons": list(dict.fromkeys(reasons)),
        }
    )


def _numeric_values_equal(a: Any, b: Any) -> bool:
    try:
        return to_finite_decimal(a, field_name="a") == to_finite_decimal(b, field_name="b")
    except ValidationDomainError:
        return str(a).strip() == str(b).strip()


def reconcile_llm_and_regex(
    llm_extraction: CommercialOfferExtraction,
    regex_extraction: CommercialOfferExtraction,
    *,
    expected_currency: str | None = None,
) -> CommercialOfferExtraction:
    """Cross-check LLM numeric/currency extractions against deterministic regex baseline.

    - Agreement -> higher confidence
    - Disagreement -> status=CONFLICTING + human review required
    """
    updates: dict[str, Any] = {}
    conflicts = list(llm_extraction.conflicts)
    reasons = list(llm_extraction.human_review_reasons)
    agreements = 0
    disagreements = 0

    for fname in CROSS_CHECK_NUMERIC_FIELDS:
        llm_f: ExtractedField = getattr(llm_extraction, fname)
        reg_f: ExtractedField = getattr(regex_extraction, fname)

        if reg_f.status == FieldProvenanceStatus.CONFLICTING:
            updates[fname] = reg_f
            disagreements += 1
            for c in regex_extraction.conflicts:
                if fname in c and c not in conflicts:
                    conflicts.append(c)
            continue

        if llm_f.status == FieldProvenanceStatus.EXPLICIT and reg_f.status == FieldProvenanceStatus.EXPLICIT:
            if _numeric_values_equal(llm_f.value, reg_f.value):
                agreements += 1
            else:
                disagreements += 1
                msg = f"LLM vs regex disagreement on {fname}: llm={llm_f.value}, regex={reg_f.value}"
                conflicts.append(msg)
                reasons.append(msg)
                updates[fname] = ExtractedField(
                    value=None,
                    status=FieldProvenanceStatus.CONFLICTING,
                    evidence_span=f"{llm_f.evidence_span or ''} | {reg_f.evidence_span or ''}".strip(" |"),
                    source_message_id=llm_f.source_message_id or reg_f.source_message_id,
                    conflicting_values=[llm_f.value, reg_f.value],
                )
        elif llm_f.status == FieldProvenanceStatus.MISSING and reg_f.status == FieldProvenanceStatus.EXPLICIT:
            updates[fname] = reg_f

    # Currency cross-check
    llm_c = llm_extraction.currency
    reg_c = regex_extraction.currency
    if reg_c.status == FieldProvenanceStatus.CONFLICTING:
        updates["currency"] = reg_c
        disagreements += 1
    elif llm_c.status == FieldProvenanceStatus.EXPLICIT and reg_c.status == FieldProvenanceStatus.EXPLICIT:
        if str(llm_c.value).strip().upper() == str(reg_c.value).strip().upper():
            agreements += 1
        else:
            disagreements += 1
            msg = f"LLM vs regex disagreement on currency: llm={llm_c.value}, regex={reg_c.value}"
            conflicts.append(msg)
            reasons.append(msg)
            updates["currency"] = ExtractedField(
                value=None,
                status=FieldProvenanceStatus.CONFLICTING,
                evidence_span=f"{llm_c.evidence_span or ''} | {reg_c.evidence_span or ''}".strip(" |"),
                source_message_id=llm_c.source_message_id or reg_c.source_message_id,
                conflicting_values=[llm_c.value, reg_c.value],
            )
    elif llm_c.status == FieldProvenanceStatus.MISSING and reg_c.status == FieldProvenanceStatus.EXPLICIT:
        updates["currency"] = reg_c

    # Fill missing non-numeric fields if regex found explicit evidence
    for fname in ("product", "payment_terms", "delivery_date", "warranty"):
        llm_f = getattr(llm_extraction, fname)
        reg_f = getattr(regex_extraction, fname)
        if llm_f.status == FieldProvenanceStatus.MISSING and reg_f.status == FieldProvenanceStatus.EXPLICIT:
            updates[fname] = reg_f

    # Confidence adjustment
    conf = llm_extraction.confidence
    if agreements > 0 and disagreements == 0 and not llm_extraction.dropped_unverified_spans:
        conf = min(0.98, round(conf + 0.08, 2))
    elif disagreements > 0:
        conf = min(conf, 0.45)

    merged = llm_extraction.model_copy(
        update={
            **updates,
            "extraction_mode": "hybrid",
            "conflicts": list(dict.fromkeys(conflicts)),
            "human_review_reasons": list(dict.fromkeys(reasons)),
            "requires_human_review": (
                llm_extraction.requires_human_review
                or regex_extraction.requires_human_review
                or disagreements > 0
                or bool(conflicts)
            ),
            "confidence": conf,
        }
    )
    return recompute_deterministic_totals(merged, expected_currency=expected_currency)


def extract_offer_hybrid(
    messages: list[dict[str, Any]],
    *,
    expected_currency: str | None = None,
    provider: Any | None = None,
    context: dict[str, Any] | None = None,
) -> CommercialOfferExtraction:
    """Full 5-stage Hybrid Extraction Pipeline:
    (a) sanitize & flag injection (never silent skip);
    (b) LLMProvider structured output with retry + deterministic fallback;
    (c) literal evidence_span verification;
    (d) deterministic regex numeric/currency cross-check;
    (e) fixed-point Decimal total/currency recomputation.
    """
    from app.infrastructure.ai.provider import DeterministicProvider, get_llm_provider

    # Stage (a): Sanitize untrusted inputs and run deterministic baseline
    regex_baseline = extract_commercial_offer(messages, expected_currency=expected_currency)
    if regex_baseline.injection_detected:
        # Never forward prompt-injected text into an external LLM; route to human review & preserve rules
        return regex_baseline.model_copy(
            update={
                "extraction_mode": "hybrid",
                "requires_human_review": True,
            }
        )

    active_provider = provider if provider is not None else get_llm_provider()
    if isinstance(active_provider, DeterministicProvider):
        return regex_baseline.model_copy(update={"extraction_mode": "hybrid"})

    # Stage (b): Invoke configured LLM provider (returns Pydantic-validated CommercialOfferExtraction)
    ctx = dict(context or {})
    if expected_currency:
        ctx["expected_currency"] = expected_currency
    llm_raw = active_provider.extract_offer(messages, ctx)

    # If provider fell back to deterministic internally, honor validation_failed flag and return safely
    if llm_raw.provider == "deterministic-fallback":
        return regex_baseline.model_copy(
            update={
                "extraction_mode": "hybrid",
                "provider": llm_raw.provider,
                "model": llm_raw.model,
                "latency_ms": llm_raw.latency_ms,
                "validation_failed": True,
                "requires_human_review": True,
                "human_review_reasons": list(
                    dict.fromkeys(
                        regex_baseline.human_review_reasons
                        + ["LLM extraction failed or timed out; fell back to deterministic extractor."]
                    )
                ),
            }
        )

    # Stage (c): Verify every evidence_span literally exists in source messages
    span_verified = verify_evidence_spans(llm_raw, messages)

    # Stage (d) & (e): Cross-check against deterministic regex + Decimal total recomputation
    return reconcile_llm_and_regex(
        span_verified,
        regex_baseline,
        expected_currency=expected_currency,
    )
