from decimal import Decimal
from typing import Any

from app.domain.negotiation.financial import quantize_money, to_finite_decimal
from app.domain.negotiation.models import (
    IssueDirection,
    IssueSpec,
    IssueType,
    ZopaResult,
)

TWO = Decimal("2")


def compute_zopa(
    issues: list[IssueSpec],
    *,
    counterparty_reservation_bounds: dict[str, Any] | None = None,
    source_basis: str = "UNAVAILABLE",
) -> ZopaResult:
    """
    Calculate ZOPA strictly using fixed-point Decimal arithmetic ONLY when valid counterparty
    reservation bounds are provided (e.g., SIMULATION mode or explicitly labeled estimates).
    Never fabricates private counterparty reservation prices in LIVE mode.
    """
    if not counterparty_reservation_bounds:
        return ZopaResult(
            status="INSUFFICIENT_DATA",
            mode="UNKNOWN",
            zopa_exists=None,
            source_basis="UNAVAILABLE",
            single_issue_range=None,
            explanation=(
                "Counterparty reservation constraints are unknown. ZOPA is intentionally "
                "not displayed to avoid fabricating private counterparty information."
            ),
        )

    if len(issues) == 1 and issues[0].issue_type == IssueType.NUMERIC:
        issue = issues[0]
        if issue.issue_key not in counterparty_reservation_bounds:
            return ZopaResult(
                status="INSUFFICIENT_DATA",
                mode="SINGLE_ISSUE",
                zopa_exists=None,
                source_basis="UNAVAILABLE",
                single_issue_range=None,
                explanation=f"Missing counterparty reservation bound for '{issue.issue_key}'.",
            )
        our_res = to_finite_decimal(issue.reservation_value, field_name=f"{issue.issue_key}.reservation_value")
        cp_res = to_finite_decimal(
            counterparty_reservation_bounds[issue.issue_key],
            field_name=f"counterparty.{issue.issue_key}",
        )

        if issue.direction == IssueDirection.HIGHER_IS_BETTER:
            # Seller min = our_res, Buyer max = cp_res
            exists = cp_res >= our_res
            low, high = our_res, cp_res
        else:
            # Buyer max = our_res, Seller min = cp_res
            exists = our_res >= cp_res
            low, high = cp_res, our_res

        if not exists:
            return ZopaResult(
                status="NO_ZOPA",
                mode="SINGLE_ISSUE",
                zopa_exists=False,
                source_basis=source_basis,
                single_issue_range=None,
                explanation=f"No overlap between our reservation ({our_res}) and counterparty bound ({cp_res}).",
            )

        low_q = quantize_money(low)
        high_q = quantize_money(high)
        width_q = quantize_money(high_q - low_q)
        midpoint_q = quantize_money((low_q + high_q) / TWO)
        return ZopaResult(
            status="CALCULATED",
            mode="SINGLE_ISSUE",
            zopa_exists=True,
            source_basis=source_basis,
            single_issue_range={
                "min": float(low_q),
                "max": float(high_q),
                "width": float(width_q),
                "midpoint": float(midpoint_q),
            },
            explanation=f"Feasible single-issue ZOPA [{low_q:.2f}, {high_q:.2f}] (width {width_q:.2f}).",
        )

    # Multi-issue feasibility: check numeric reservation overlaps (never claims a single scalar ZOPA)
    overlaps = 0
    conflicts = 0
    for issue in issues:
        if issue.issue_type != IssueType.NUMERIC or issue.issue_key not in counterparty_reservation_bounds:
            continue
        our_res = to_finite_decimal(issue.reservation_value, field_name=f"{issue.issue_key}.reservation_value")
        cp_res = to_finite_decimal(
            counterparty_reservation_bounds[issue.issue_key],
            field_name=f"counterparty.{issue.issue_key}",
        )
        if issue.direction == IssueDirection.HIGHER_IS_BETTER:
            if cp_res >= our_res:
                overlaps += 1
            else:
                conflicts += 1
        else:
            if our_res >= cp_res:
                overlaps += 1
            else:
                conflicts += 1

    if overlaps == 0 and conflicts == 0:
        return ZopaResult(
            status="INSUFFICIENT_DATA",
            mode="MULTI_ISSUE",
            zopa_exists=None,
            source_basis="UNAVAILABLE",
            single_issue_range=None,
            explanation="Insufficient numeric issue bounds to evaluate multi-issue ZOPA.",
        )

    exists = overlaps > 0
    return ZopaResult(
        status="CALCULATED" if exists else "NO_ZOPA",
        mode="MULTI_ISSUE",
        zopa_exists=exists,
        source_basis=source_basis,
        single_issue_range=None,
        explanation=(
            f"Multi-issue package trade-off space available ({overlaps} overlapping issue(s), {conflicts} conflicting issue(s))."
            if exists
            else f"No overlapping numeric reservation bounds across {conflicts} issue(s); trade-offs on categorical issues or BATNA activation required."
        ),
    )
