from typing import Any

from app.domain.negotiation.models import (
    IssueDirection,
    IssueSpec,
    IssueType,
    StrategyCandidate,
)
from app.domain.negotiation.utility import evaluate_offer


def _interpolate_issue(issue: IssueSpec, concession_fraction: float, current_terms: dict[str, Any] | None) -> Any:
    """
    concession_fraction in [0.0, 1.0]: 0.0 = hold at target, 1.0 = move to reservation bound.
    Always respects hard_min / hard_max.
    """
    if issue.issue_type == IssueType.CATEGORICAL:
        scores = issue.curve_params.get("scores", {})
        ordered = sorted(scores.items(), key=lambda kv: float(kv[1]), reverse=True)
        if not ordered:
            return issue.target_value
        idx = min(len(ordered) - 1, int(round(concession_fraction * (len(ordered) - 1))))
        return ordered[idx][0]

    target = float(issue.target_value)
    reservation = float(issue.reservation_value)
    val = target + (reservation - target) * concession_fraction

    # If counterparty offered something even better than our interpolated move, don't concede past it
    if current_terms and issue.issue_key in current_terms:
        cp_val = float(current_terms[issue.issue_key])
        if issue.direction == IssueDirection.HIGHER_IS_BETTER:
            val = max(val, cp_val)
        else:
            val = min(val, cp_val)

    if issue.hard_min is not None:
        val = max(issue.hard_min, val)
    if issue.hard_max is not None:
        val = min(issue.hard_max, val)

    return round(val, 2)


def generate_candidate_strategies(
    issues: list[IssueSpec],
    *,
    latest_counterparty_terms: dict[str, Any] | None,
    batna_utility: float,
    rounds_completed: int,
    max_rounds: int,
    max_discount_pct: float | None = None,
    approval_discount_threshold_pct: float | None = None,
) -> list[StrategyCandidate]:
    """
    Generate multi-issue counteroffer strategies with transparent utility, concession cost,
    and explicit uncertainty notes (never fabricated calibrated probabilities).
    """
    progress = min(1.0, rounds_completed / max(1, max_rounds))

    # Identify lower-weight issues for value-creating logrolling (concede low-weight, protect high-weight)
    sorted_by_weight = sorted(issues, key=lambda i: i.weight)
    low_weight_keys = {i.issue_key for i in sorted_by_weight[: max(1, len(issues) // 2)]}

    strategy_specs = [
        (
            "COMPETITIVE",
            "Competitive Anchor",
            lambda iss: 0.12 + 0.10 * progress,
            "Protects high-value targets with minimal concessions; best when BATNA is strong.",
        ),
        (
            "VALUE_CREATING",
            "Multi-Issue Value Creating (Logrolling)",
            lambda iss: (0.65 if iss.issue_key in low_weight_keys else 0.15),
            "Concedes on lower-weight issues while firmly defending top-priority issues to expand joint value.",
        ),
        (
            "COLLABORATIVE",
            "Collaborative Balanced Package",
            lambda iss: 0.35 + 0.15 * progress,
            "Offers moderate balanced concessions across issues to accelerate mutual agreement.",
        ),
        (
            "CONCESSION_BASED",
            "Concession-Driven Convergence",
            lambda iss: 0.55 + 0.20 * progress,
            "Moves decisively toward reservation bounds to unblock stalled negotiations.",
        ),
        (
            "TIME_SENSITIVE",
            "Time-Boxed Fast Close",
            lambda iss: 0.45 + 0.30 * progress,
            "Prioritizes closing speed before deadline while remaining above BATNA.",
        ),
    ]

    candidates: list[StrategyCandidate] = []
    for stype, label, fn, rationale in strategy_specs:
        proposed = {
            iss.issue_key: _interpolate_issue(iss, min(0.95, fn(iss)), latest_counterparty_terms)
            for iss in issues
        }
        ev = evaluate_offer(
            issues,
            proposed,
            batna_utility=batna_utility,
            max_discount_pct=max_discount_pct,
            approval_discount_threshold_pct=approval_discount_threshold_pct,
        )
        concession_cost = round(max(0.0, 1.0 - ev.total_utility), 4)
        candidates.append(
            StrategyCandidate(
                strategy_type=stype,
                label=label,
                proposed_terms=proposed,
                our_utility=ev.total_utility,
                concession_cost=concession_cost,
                constraint_safe=ev.is_feasible and ev.meets_batna,
                requires_human_approval=ev.requires_human_approval,
                rationale=rationale,
                uncertainty_note=(
                    "Acceptance likelihood is not shown as a precise probability because counterparty "
                    "internal utility weights are unobserved."
                ),
            )
        )

    candidates.sort(key=lambda c: (c.constraint_safe, c.our_utility), reverse=True)
    return candidates
