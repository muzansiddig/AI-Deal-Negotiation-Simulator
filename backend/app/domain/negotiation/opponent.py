from typing import Any

from app.domain.negotiation.models import (
    IssueDirection,
    IssueSpec,
    IssueType,
    NegotiationAction,
    OpponentConfig,
    OpponentDecision,
)
from app.domain.negotiation.utility import compute_issue_utility


def build_opponent_issue_specs(our_issues: list[IssueSpec], config: OpponentConfig) -> list[IssueSpec]:
    """
    Construct the independent simulated opponent's mirrored preference model.
    Strictly used ONLY in SIMULATION mode.
    """
    opp_issues: list[IssueSpec] = []
    raw_weights = [float(config.weights_override.get(i.issue_key, i.weight)) for i in our_issues]
    weight_sum = sum(raw_weights) or 1.0

    # Difficulty controls how tight the opponent's reservation bound is
    tightness = {"EASY": 0.12, "MEDIUM": 0.0, "HARD": -0.08}.get(config.difficulty.upper(), 0.0)

    for idx, iss in enumerate(our_issues):
        w = raw_weights[idx] / weight_sum
        opp_dir = (
            IssueDirection.LOWER_IS_BETTER
            if iss.direction == IssueDirection.HIGHER_IS_BETTER
            else IssueDirection.HIGHER_IS_BETTER
        )
        if iss.issue_type == IssueType.CATEGORICAL:
            our_scores = iss.curve_params.get("scores", {})
            opp_scores = {k: round(1.0 - float(v), 4) for k, v in our_scores.items()}
            ordered = sorted(opp_scores.items(), key=lambda kv: kv[1], reverse=True)
            opp_target = config.target_overrides.get(iss.issue_key, ordered[0][0] if ordered else iss.reservation_value)
            opp_res = config.reservation_overrides.get(iss.issue_key, ordered[-1][0] if ordered else iss.target_value)
            opp_issues.append(
                IssueSpec(
                    issue_key=iss.issue_key,
                    label=iss.label,
                    issue_type=IssueType.CATEGORICAL,
                    direction=opp_dir,
                    weight=w,
                    utility_curve=iss.utility_curve,
                    target_value=opp_target,
                    reservation_value=opp_res,
                    curve_params={"scores": opp_scores},
                )
            )
        else:
            our_t = float(iss.target_value)
            our_r = float(iss.reservation_value)
            span = our_t - our_r
            # Opponent target sits past our reservation; opponent reservation overlaps near our midpoint/target depending on difficulty
            default_opp_target = round(our_r - span * 0.25, 2)
            default_opp_res = round(our_r + span * (0.78 + tightness), 2)
            opp_target = float(config.target_overrides.get(iss.issue_key, default_opp_target))
            opp_res = float(config.reservation_overrides.get(iss.issue_key, default_opp_res))
            opp_issues.append(
                IssueSpec(
                    issue_key=iss.issue_key,
                    label=iss.label,
                    issue_type=IssueType.NUMERIC,
                    direction=opp_dir,
                    weight=w,
                    utility_curve=iss.utility_curve,
                    target_value=opp_target,
                    reservation_value=opp_res,
                    curve_params=iss.curve_params,
                )
            )
    return opp_issues


def simulate_opponent_response(
    our_issues: list[IssueSpec],
    *,
    incoming_terms: dict[str, Any],
    config: OpponentConfig,
    round_number: int,
) -> OpponentDecision:
    opp_issues = build_opponent_issue_specs(our_issues, config)
    opp_utility = round(
        sum(compute_issue_utility(iss, incoming_terms[iss.issue_key]).weighted_utility for iss in opp_issues),
        4,
    )

    style = config.style.upper()
    base_threshold = config.acceptance_utility_threshold
    # Opponent relaxes acceptance threshold slightly as rounds progress, except HARDLINER
    decay = 0.04 if style == "COLLABORATIVE" else 0.025 if style == "COMPETITIVE" else 0.01
    effective_threshold = max(0.35, base_threshold - decay * max(0, round_number - 1))

    if opp_utility >= effective_threshold:
        return OpponentDecision(
            action=NegotiationAction.ACCEPT,
            terms=dict(incoming_terms),
            opponent_utility=opp_utility,
            message=(
                f"Simulated opponent ({style}/{config.difficulty}) accepts the package "
                f"(opponent utility {opp_utility:.2f} >= threshold {effective_threshold:.2f})."
            ),
        )

    if round_number >= config.patience_rounds and opp_utility < 0.35:
        return OpponentDecision(
            action=NegotiationAction.WALK_AWAY,
            terms=dict(incoming_terms),
            opponent_utility=opp_utility,
            message=(
                f"Simulated opponent walked away after round {round_number}/{config.patience_rounds}: "
                f"offer remained unacceptable (opponent utility {opp_utility:.2f})."
            ),
        )

    # Generate counteroffer moving from opponent target toward opponent reservation based on style & round
    concession_speed = 0.20 if style == "COLLABORATIVE" else 0.13 if style == "COMPETITIVE" else 0.08
    frac = min(0.85, 0.15 + concession_speed * round_number)

    counter_terms: dict[str, Any] = {}
    for iss in opp_issues:
        if iss.issue_type == IssueType.CATEGORICAL:
            scores = iss.curve_params.get("scores", {})
            ordered = sorted(scores.items(), key=lambda kv: float(kv[1]), reverse=True)
            idx = min(len(ordered) - 1, int(round(frac * (len(ordered) - 1))))
            counter_terms[iss.issue_key] = ordered[idx][0]
        else:
            t_val = float(iss.target_value)
            r_val = float(iss.reservation_value)
            counter_terms[iss.issue_key] = round(t_val + (r_val - t_val) * frac, 2)

    return OpponentDecision(
        action=NegotiationAction.COUNTEROFFER,
        terms=counter_terms,
        opponent_utility=opp_utility,
        message=(
            f"Simulated opponent ({style}/{config.difficulty}) rejected round {round_number} offer "
            f"(opponent utility {opp_utility:.2f} < {effective_threshold:.2f}) and issued a counteroffer."
        ),
    )
