from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum


class LeadStatus(StrEnum):
    NEW = "NEW"
    CONTACTED = "CONTACTED"
    QUALIFIED = "QUALIFIED"
    UNQUALIFIED = "UNQUALIFIED"
    PROPOSAL = "PROPOSAL"
    NEGOTIATION = "NEGOTIATION"
    WON = "WON"
    LOST = "LOST"


@dataclass(frozen=True)
class LeadQualificationCriteria:
    has_confirmed_budget: bool = False
    is_decision_maker: bool = False
    has_clear_need: bool = False
    timeline_days: int | None = None
    estimated_value: Decimal = Decimal("0")
    verified_contact_channels: int = 0


def calculate_lead_qualification_score(criteria: LeadQualificationCriteria) -> dict:
    """
    Deterministic, explainable BANT + commercial qualification scorer (0..100).
    AI may extract evidence into criteria flags, but code always calculates the score.
    """
    breakdown: list[dict] = []

    budget_pts = 25 if criteria.has_confirmed_budget else 0
    breakdown.append(
        {
            "criterion": "confirmed_budget",
            "points": budget_pts,
            "max_points": 25,
            "reason": "Customer confirmed commercial budget." if budget_pts else "Budget not yet confirmed.",
        }
    )

    authority_pts = 20 if criteria.is_decision_maker else 0
    breakdown.append(
        {
            "criterion": "decision_authority",
            "points": authority_pts,
            "max_points": 20,
            "reason": "Direct decision-maker engaged." if authority_pts else "Decision-maker authority unverified.",
        }
    )

    need_pts = 20 if criteria.has_clear_need else 0
    breakdown.append(
        {
            "criterion": "verified_need",
            "points": need_pts,
            "max_points": 20,
            "reason": "Clear business need documented." if need_pts else "Business need still exploratory.",
        }
    )

    if criteria.timeline_days is not None and criteria.timeline_days > 0:
        if criteria.timeline_days <= 30:
            timeline_pts, timeline_reason = 15, f"Near-term purchase window ({criteria.timeline_days} days)."
        elif criteria.timeline_days <= 90:
            timeline_pts, timeline_reason = 8, f"Mid-term purchase window ({criteria.timeline_days} days)."
        else:
            timeline_pts, timeline_reason = 2, f"Long-term horizon ({criteria.timeline_days} days)."
    else:
        timeline_pts, timeline_reason = 0, "Purchase timeline unknown."
    breakdown.append(
        {"criterion": "purchase_timeline", "points": timeline_pts, "max_points": 15, "reason": timeline_reason}
    )

    val = criteria.estimated_value or Decimal("0")
    if val >= Decimal("50000"):
        val_pts, val_reason = 10, f"Enterprise deal value ({val})."
    elif val >= Decimal("10000"):
        val_pts, val_reason = 6, f"Mid-market deal value ({val})."
    elif val > Decimal("0"):
        val_pts, val_reason = 3, f"Starter deal value ({val})."
    else:
        val_pts, val_reason = 0, "Estimated deal value not provided."
    breakdown.append(
        {"criterion": "estimated_value", "points": val_pts, "max_points": 10, "reason": val_reason}
    )

    channels = max(0, int(criteria.verified_contact_channels or 0))
    if channels >= 2:
        ch_pts, ch_reason = 10, f"{channels} verified communication channels."
    elif channels == 1:
        ch_pts, ch_reason = 5, "1 verified communication channel."
    else:
        ch_pts, ch_reason = 0, "No verified contact channels."
    breakdown.append(
        {"criterion": "verified_channels", "points": ch_pts, "max_points": 10, "reason": ch_reason}
    )

    total = sum(item["points"] for item in breakdown)
    recommended_status = LeadStatus.QUALIFIED if total >= 60 else LeadStatus.CONTACTED if total >= 25 else LeadStatus.NEW

    return {
        "score": total,
        "recommended_status": recommended_status.value,
        "breakdown": breakdown,
    }
