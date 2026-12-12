from datetime import datetime
from typing import Any

from app.domain.negotiation.models import IssueSpec, NegotiationActor, NegotiationState


def compute_deterministic_evaluation(
    *,
    state: NegotiationState | str,
    batna_utility: float,
    issues: list[IssueSpec],
    rounds: list[dict[str, Any]],
    created_at: datetime,
    closed_at: datetime | None,
) -> dict[str, Any]:
    """
    Compute all 8 measurable deterministic negotiation metrics purely in code.
    Kept completely separate from any optional LLM semantic evaluation.
    """
    st = NegotiationState(state)
    total_rounds = len(rounds)
    feasible_rounds = sum(1 for r in rounds if r.get("is_feasible", True))
    constraint_compliance_rate = round((feasible_rounds / total_rounds) * 100.0, 2) if total_rounds else 100.0

    our_offers = [r for r in rounds if r.get("actor") == NegotiationActor.OUR_TEAM.value and r.get("utility_score") is not None]
    final_round = rounds[-1] if rounds else None
    final_utility = float(final_round["utility_score"]) if (final_round and final_round.get("utility_score") is not None) else 0.0

    # Utility Achievement: final utility vs 1.0 target (0 if no agreement)
    agreed = st == NegotiationState.ACCEPTED
    utility_achievement = round(final_utility * 100.0, 2) if agreed else 0.0
    economic_surplus_over_batna = round(final_utility - float(batna_utility), 4) if agreed else 0.0

    # Concession efficiency: how much utility was retained relative to our opening offer
    if len(our_offers) >= 2:
        opening_u = float(our_offers[0]["utility_score"])
        closing_u = float(our_offers[-1]["utility_score"])
        total_concession = max(0.0, opening_u - closing_u)
        concession_efficiency = round(max(0.0, min(100.0, (1.0 - total_concession) * 100.0)), 2)

        # Negotiation consistency: monotonic diminishing concession pattern check
        deltas = [
            float(our_offers[i]["utility_score"]) - float(our_offers[i + 1]["utility_score"])
            for i in range(len(our_offers) - 1)
        ]
        reversals = sum(1 for d in deltas if d < -0.05)
        negotiation_consistency = round(max(0.0, 100.0 - reversals * 25.0), 2)
    else:
        concession_efficiency = 100.0 if agreed else 50.0
        negotiation_consistency = 100.0

    # Agreement Quality: combines utility achievement, BATNA clearance, and constraint compliance
    agreement_quality = (
        round(
            min(
                100.0,
                utility_achievement * 0.65
                + (20.0 if final_utility >= float(batna_utility) else 0.0)
                + constraint_compliance_rate * 0.15,
            ),
            2,
        )
        if agreed
        else 0.0
    )

    duration_seconds = (
        max(0, int((closed_at - created_at).total_seconds())) if closed_at is not None else 0
    )

    # Outcome compared with target price (if a numeric 'price' issue exists)
    outcome_vs_target_pct: float | None = None
    price_issue = next((i for i in issues if i.issue_key == "price"), None)
    if agreed and price_issue and final_round and "price" in (final_round.get("terms_json") or {}):
        target_p = float(price_issue.target_value)
        final_p = float(final_round["terms_json"]["price"])
        if target_p > 0:
            outcome_vs_target_pct = round((final_p / target_p) * 100.0, 2)

    return {
        "final_state": st.value,
        "total_rounds": total_rounds,
        "utility_achievement_pct": utility_achievement,
        "economic_surplus_over_batna": economic_surplus_over_batna,
        "concession_efficiency_pct": concession_efficiency,
        "agreement_quality_score": agreement_quality,
        "negotiation_consistency_pct": negotiation_consistency,
        "constraint_compliance_rate_pct": constraint_compliance_rate,
        "duration_seconds": duration_seconds,
        "outcome_vs_target_pct": outcome_vs_target_pct,
    }
