from decimal import Decimal
from typing import Any

from app.core.errors import ValidationDomainError
from app.domain.negotiation.financial import (
    calculate_commercial_totals,
    normalize_currency,
    quantize_rate,
    to_finite_decimal,
)
from app.domain.negotiation.models import (
    ConstraintViolation,
    IssueDirection,
    IssueSpec,
    IssueType,
    IssueUtilityDetail,
    OfferEvaluation,
    UtilityCurve,
)

ZERO = Decimal("0")
ONE = Decimal("1")
HUNDRED = Decimal("100")
WEIGHT_TOLERANCE = Decimal("0.002")
EPSILON = Decimal("1e-9")


def _clamp01_dec(v: Decimal) -> Decimal:
    if v < ZERO:
        return ZERO
    if v > ONE:
        return ONE
    return v


def validate_issue_weights(issues: list[IssueSpec]) -> None:
    if not issues:
        raise ValidationDomainError("A deal must define at least one negotiable issue.")
    seen_keys: set[str] = set()
    total_weight = ZERO
    for issue in issues:
        if issue.issue_key in seen_keys:
            raise ValidationDomainError(f"Duplicate issue_key: {issue.issue_key}")
        seen_keys.add(issue.issue_key)

        weight = to_finite_decimal(issue.weight, field_name=f"{issue.issue_key}.weight")
        if weight <= ZERO or weight > ONE:
            raise ValidationDomainError(f"Issue '{issue.issue_key}' weight must be in (0, 1].")

        if issue.issue_type == IssueType.NUMERIC:
            hard_min = (
                to_finite_decimal(issue.hard_min, field_name=f"{issue.issue_key}.hard_min")
                if issue.hard_min is not None
                else None
            )
            hard_max = (
                to_finite_decimal(issue.hard_max, field_name=f"{issue.issue_key}.hard_max")
                if issue.hard_max is not None
                else None
            )
            if hard_min is not None and hard_max is not None and hard_min > hard_max:
                raise ValidationDomainError(f"Issue '{issue.issue_key}' hard_min cannot exceed hard_max.")
        total_weight += weight

    if abs(total_weight - ONE) > WEIGHT_TOLERANCE:
        raise ValidationDomainError(
            f"Issue weights must sum to 1.0000 (currently {total_weight:.4f})."
        )


def _linear_numeric_utility(issue: IssueSpec, x: Decimal) -> Decimal:
    target = to_finite_decimal(issue.target_value, field_name=f"{issue.issue_key}.target_value")
    reservation = to_finite_decimal(issue.reservation_value, field_name=f"{issue.issue_key}.reservation_value")
    if abs(target - reservation) < EPSILON:
        if issue.direction == IssueDirection.HIGHER_IS_BETTER:
            return ONE if x >= target else ZERO
        return ONE if x <= target else ZERO

    if issue.direction == IssueDirection.HIGHER_IS_BETTER:
        return _clamp01_dec((x - reservation) / (target - reservation))
    return _clamp01_dec((reservation - x) / (reservation - target))


def compute_issue_utility(issue: IssueSpec, offered_value: Any) -> IssueUtilityDetail:
    weight = to_finite_decimal(issue.weight, field_name=f"{issue.issue_key}.weight")

    if issue.issue_type == IssueType.CATEGORICAL or issue.utility_curve == UtilityCurve.CATEGORICAL:
        score_map = issue.curve_params.get("scores", {})
        if offered_value is None or isinstance(offered_value, bool):
            raise ValidationDomainError(f"Issue '{issue.issue_key}' requires a valid categorical option.")
        key = str(offered_value)
        if key not in score_map:
            raise ValidationDomainError(
                f"Invalid categorical option '{key}' for issue '{issue.issue_key}'. "
                f"Allowed: {sorted(score_map.keys())}"
            )
        u = _clamp01_dec(to_finite_decimal(score_map[key], field_name=f"{issue.issue_key}.score[{key}]"))
        raw_q = quantize_rate(u)
        weighted_q = quantize_rate(u * weight)
        return IssueUtilityDetail(
            issue_key=issue.issue_key,
            label=issue.label,
            offered_value=key,
            weight=float(weight),
            raw_utility=float(raw_q),
            weighted_utility=float(weighted_q),
            curve=UtilityCurve.CATEGORICAL.value,
            explanation=f"Categorical option '{key}' maps to utility {u:.2f}.",
        )

    x = to_finite_decimal(offered_value, field_name=issue.issue_key)

    if issue.utility_curve == UtilityCurve.LINEAR:
        u = _linear_numeric_utility(issue, x)
        expl = f"Linear utility between reservation ({issue.reservation_value}) and target ({issue.target_value}): {u:.2f}."

    elif issue.utility_curve == UtilityCurve.PIECEWISE_LINEAR:
        pts = sorted(
            [
                (
                    to_finite_decimal(p[0], field_name=f"{issue.issue_key}.point.x"),
                    _clamp01_dec(to_finite_decimal(p[1], field_name=f"{issue.issue_key}.point.u")),
                )
                for p in issue.curve_params.get("points", [])
            ],
            key=lambda p: p[0],
        )
        if len(pts) < 2:
            u = _linear_numeric_utility(issue, x)
            expl = f"Piecewise fallback to linear utility: {u:.2f}."
        elif x <= pts[0][0]:
            u = pts[0][1]
            expl = f"Piecewise value <= lowest breakpoint ({pts[0][0]}): {u:.2f}."
        elif x >= pts[-1][0]:
            u = pts[-1][1]
            expl = f"Piecewise value >= highest breakpoint ({pts[-1][0]}): {u:.2f}."
        else:
            u = ZERO
            for idx in range(len(pts) - 1):
                x0, u0 = pts[idx]
                x1, u1 = pts[idx + 1]
                if x0 <= x <= x1:
                    denom = x1 - x0
                    ratio = (x - x0) / denom if denom > EPSILON else ZERO
                    u = _clamp01_dec(u0 + ratio * (u1 - u0))
                    break
            expl = f"Piecewise linear interpolation at {x}: {u:.2f}."

    elif issue.utility_curve == UtilityCurve.THRESHOLD:
        threshold = to_finite_decimal(
            issue.curve_params.get("threshold", issue.reservation_value),
            field_name=f"{issue.issue_key}.threshold",
        )
        below_u = _clamp01_dec(
            to_finite_decimal(issue.curve_params.get("below_utility", 0), field_name=f"{issue.issue_key}.below_utility")
        )
        meets = x >= threshold if issue.direction == IssueDirection.HIGHER_IS_BETTER else x <= threshold
        u = ONE if meets else below_u
        expl = f"Threshold ({threshold}) {'met' if meets else 'missed'} -> utility {u:.2f}."

    elif issue.utility_curve == UtilityCurve.NONLINEAR:
        alpha = to_finite_decimal(
            issue.curve_params.get("exponent", Decimal("0.6")),
            field_name=f"{issue.issue_key}.exponent",
        )
        if alpha <= ZERO:
            raise ValidationDomainError(f"Nonlinear exponent for '{issue.issue_key}' must be > 0.")
        u_lin = _linear_numeric_utility(issue, x)
        # Compute deterministic power on [0, 1] using Decimal.ln()/exp() when u_lin > 0
        if u_lin <= ZERO:
            u = ZERO
        elif u_lin >= ONE:
            u = ONE
        else:
            u = _clamp01_dec((u_lin.ln() * alpha).exp())
        expl = f"Nonlinear utility (u_linear={u_lin:.2f} ^ {alpha}) = {u:.2f}."

    else:
        u = _linear_numeric_utility(issue, x)
        expl = f"Utility: {u:.2f}."

    raw_q = quantize_rate(u)
    weighted_q = quantize_rate(u * weight)
    return IssueUtilityDetail(
        issue_key=issue.issue_key,
        label=issue.label,
        offered_value=float(x),
        weight=float(weight),
        raw_utility=float(raw_q),
        weighted_utility=float(weighted_q),
        curve=issue.utility_curve.value,
        explanation=expl,
    )


def evaluate_offer(
    issues: list[IssueSpec],
    offer_terms: dict[str, Any],
    *,
    batna_utility: float | Decimal,
    max_discount_pct: float | Decimal | None = None,
    approval_discount_threshold_pct: float | Decimal | None = None,
    deal_currency: str | None = None,
) -> OfferEvaluation:
    """
    Validate offer structure against issue definitions, currency equality, commercial total math,
    and hard/organization policy constraints using fixed-point Decimal arithmetic.
    """
    validate_issue_weights(issues)
    batna_dec = to_finite_decimal(batna_utility, field_name="batna_utility")
    max_disc_dec = (
        to_finite_decimal(max_discount_pct, field_name="max_discount_pct")
        if max_discount_pct is not None
        else None
    )
    approval_disc_dec = (
        to_finite_decimal(approval_discount_threshold_pct, field_name="approval_discount_threshold_pct")
        if approval_discount_threshold_pct is not None
        else None
    )

    # Strict currency consistency validation when offer includes a currency field
    if "currency" in offer_terms and offer_terms["currency"] is not None:
        offer_curr = normalize_currency(str(offer_terms["currency"]), field_name="currency")
        if deal_currency is not None:
            expected_curr = normalize_currency(deal_currency, field_name="deal_currency")
            if offer_curr != expected_curr:
                raise ValidationDomainError(
                    f"Currency mismatch: offer currency '{offer_curr}' does not match deal currency '{expected_curr}'."
                )

    # Cross-check unit_price * quantity == total_price when all three commercial fields are provided
    if (
        "unit_price" in offer_terms
        and "quantity" in offer_terms
        and "total_price" in offer_terms
        and offer_terms["total_price"] is not None
    ):
        curr_for_calc = str(offer_terms.get("currency") or deal_currency or "USD")
        calculate_commercial_totals(
            unit_price=offer_terms["unit_price"],
            quantity=offer_terms["quantity"],
            currency=curr_for_calc,
            expected_currency=deal_currency,
            discount_pct=offer_terms.get("discount_pct", ZERO),
            tax_pct=offer_terms.get("tax_pct", ZERO),
            claimed_total_price=offer_terms["total_price"],
        )

    violations: list[ConstraintViolation] = []
    breakdown: list[IssueUtilityDetail] = []
    total_utility_dec = ZERO

    for issue in issues:
        if issue.issue_key not in offer_terms or offer_terms[issue.issue_key] is None:
            raise ValidationDomainError(f"Offer is missing required issue term: '{issue.issue_key}'.")

        val = offer_terms[issue.issue_key]
        detail = compute_issue_utility(issue, val)
        breakdown.append(detail)
        total_utility_dec += Decimal(str(detail.weighted_utility))

        if issue.issue_type == IssueType.NUMERIC:
            num_val = to_finite_decimal(val, field_name=issue.issue_key)

            # Financial price/unit_price terms cannot be negative or zero
            if issue.issue_key in ("price", "unit_price", "total_price") and num_val <= ZERO:
                violations.append(
                    ConstraintViolation(
                        code="INVALID_NON_POSITIVE_PRICE",
                        issue_key=issue.issue_key,
                        severity="HARD",
                        message=f"'{issue.label}' ({num_val}) must be strictly greater than zero.",
                    )
                )

            if issue.hard_min is not None:
                hard_min_dec = to_finite_decimal(issue.hard_min, field_name=f"{issue.issue_key}.hard_min")
                if num_val < hard_min_dec:
                    violations.append(
                        ConstraintViolation(
                            code="HARD_MIN_VIOLATION",
                            issue_key=issue.issue_key,
                            severity="HARD",
                            message=f"'{issue.label}' ({num_val}) is below hard minimum ({hard_min_dec}).",
                        )
                    )
            if issue.hard_max is not None:
                hard_max_dec = to_finite_decimal(issue.hard_max, field_name=f"{issue.issue_key}.hard_max")
                if num_val > hard_max_dec:
                    violations.append(
                        ConstraintViolation(
                            code="HARD_MAX_VIOLATION",
                            issue_key=issue.issue_key,
                            severity="HARD",
                            message=f"'{issue.label}' ({num_val}) exceeds hard maximum ({hard_max_dec}).",
                        )
                    )

            # Organization discount policy enforcement on price / unit_price issue
            if issue.issue_key in ("price", "unit_price"):
                target_p = to_finite_decimal(issue.target_value, field_name=f"{issue.issue_key}.target_value")
                if target_p > ZERO:
                    discount_pct = (
                        ((target_p - num_val) / target_p) * HUNDRED
                        if issue.direction == IssueDirection.HIGHER_IS_BETTER
                        else ((num_val - target_p) / target_p) * HUNDRED
                    )
                    if max_disc_dec is not None and discount_pct > max_disc_dec:
                        violations.append(
                            ConstraintViolation(
                                code="ORG_MAX_DISCOUNT_EXCEEDED",
                                issue_key=issue.issue_key,
                                severity="HARD",
                                message=(
                                    f"Price variance ({discount_pct:.2f}%) exceeds organization "
                                    f"max discount ({max_disc_dec:.2f}%)."
                                ),
                            )
                        )
                    elif approval_disc_dec is not None and discount_pct > approval_disc_dec:
                        violations.append(
                            ConstraintViolation(
                                code="HUMAN_APPROVAL_REQUIRED_DISCOUNT",
                                issue_key=issue.issue_key,
                                severity="POLICY_APPROVAL",
                                message=(
                                    f"Price variance ({discount_pct:.2f}%) exceeds auto-approval "
                                    f"threshold ({approval_disc_dec:.2f}%)."
                                ),
                            )
                        )

    total_utility_q = quantize_rate(total_utility_dec)
    batna_q = quantize_rate(batna_dec)
    has_hard = any(v.severity == "HARD" for v in violations)
    requires_approval = has_hard or any(v.severity == "POLICY_APPROVAL" for v in violations)
    meets_batna = total_utility_q >= batna_q

    if not meets_batna:
        violations.append(
            ConstraintViolation(
                code="BELOW_BATNA_UTILITY",
                issue_key=None,
                severity="POLICY_APPROVAL",
                message=f"Offer utility ({total_utility_q:.3f}) is below BATNA utility ({batna_q:.3f}).",
            )
        )

    return OfferEvaluation(
        is_feasible=not has_hard,
        meets_batna=meets_batna,
        total_utility=float(total_utility_q),
        batna_utility=float(batna_q),
        utility_surplus_over_batna=float(quantize_rate(total_utility_q - batna_q)),
        requires_human_approval=requires_approval or not meets_batna,
        breakdown=breakdown,
        violations=violations,
    )
