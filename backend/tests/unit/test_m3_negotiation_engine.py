from datetime import datetime, timedelta, timezone
import pytest

from app.core.errors import ValidationDomainError
from app.domain.negotiation.evaluator import compute_deterministic_evaluation
from app.domain.negotiation.models import (
    IssueDirection,
    IssueSpec,
    IssueType,
    NegotiationAction,
    NegotiationState,
    OpponentConfig,
    UtilityCurve,
)
from app.domain.negotiation.opponent import simulate_opponent_response
from app.domain.negotiation.state_machine import validate_negotiation_transition
from app.domain.negotiation.strategy import generate_candidate_strategies
from app.domain.negotiation.utility import compute_issue_utility, evaluate_offer, validate_issue_weights
from app.domain.negotiation.zopa import compute_zopa


def _sample_multi_issue_specs() -> list[IssueSpec]:
    return [
        IssueSpec(
            issue_key="price",
            label="Price",
            issue_type=IssueType.NUMERIC,
            direction=IssueDirection.HIGHER_IS_BETTER,
            weight=0.50,
            utility_curve=UtilityCurve.LINEAR,
            target_value=100000,
            reservation_value=80000,
            hard_min=80000,
        ),
        IssueSpec(
            issue_key="payment_terms",
            label="Payment Terms",
            issue_type=IssueType.CATEGORICAL,
            direction=IssueDirection.HIGHER_IS_BETTER,
            weight=0.20,
            utility_curve=UtilityCurve.CATEGORICAL,
            target_value="ANNUAL_UPFRONT",
            reservation_value="NET_60",
            curve_params={"scores": {"ANNUAL_UPFRONT": 1.0, "NET_30": 0.7, "NET_60": 0.3, "NET_90": 0.0}},
        ),
        IssueSpec(
            issue_key="delivery_days",
            label="Delivery Days",
            issue_type=IssueType.NUMERIC,
            direction=IssueDirection.LOWER_IS_BETTER,
            weight=0.15,
            utility_curve=UtilityCurve.THRESHOLD,
            target_value=14,
            reservation_value=30,
            hard_min=1,
            hard_max=30,
            curve_params={"threshold": 30, "below_utility": 0.0},
        ),
        IssueSpec(
            issue_key="warranty_months",
            label="Warranty Months",
            issue_type=IssueType.NUMERIC,
            direction=IssueDirection.LOWER_IS_BETTER,
            weight=0.15,
            utility_curve=UtilityCurve.NONLINEAR,
            target_value=12,
            reservation_value=36,
            hard_min=6,
            hard_max=36,
            curve_params={"exponent": 0.5},
        ),
    ]


def test_weight_validation_and_all_utility_curves():
    issues = _sample_multi_issue_specs()
    validate_issue_weights(issues)

    # Invalid weights (sum != 1.0) must fail
    with pytest.raises(ValidationDomainError):
        validate_issue_weights(issues[:2])

    # Piecewise linear curve test
    pw_issue = IssueSpec(
        issue_key="volume",
        label="Volume",
        issue_type=IssueType.NUMERIC,
        direction=IssueDirection.HIGHER_IS_BETTER,
        weight=1.0,
        utility_curve=UtilityCurve.PIECEWISE_LINEAR,
        target_value=1000,
        reservation_value=100,
        curve_params={"points": [[100, 0.0], [400, 0.6], [1000, 1.0]]},
    )
    assert compute_issue_utility(pw_issue, 250).raw_utility == pytest.approx(0.3, abs=0.001)
    assert compute_issue_utility(pw_issue, 700).raw_utility == pytest.approx(0.8, abs=0.001)

    # Evaluate exact multi-issue offer:
    # price=90000 -> 0.5*0.50=0.25; payment=NET_30 -> 0.7*0.20=0.14;
    # delivery=20 (<=30 threshold) -> 1.0*0.15=0.15; warranty=24 (u_lin=0.5, 0.5^0.5=0.7071)*0.15=0.1061
    ev = evaluate_offer(
        issues,
        {"price": 90000, "payment_terms": "NET_30", "delivery_days": 20, "warranty_months": 24},
        batna_utility=0.35,
        max_discount_pct=15.0,
        approval_discount_threshold_pct=5.0,
    )
    assert ev.is_feasible is True
    assert ev.meets_batna is True
    assert ev.total_utility == pytest.approx(0.6461, abs=0.002)
    # 10% discount > 5% approval threshold -> requires human approval
    assert ev.requires_human_approval is True
    assert any(v.code == "HUMAN_APPROVAL_REQUIRED_DISCOUNT" for v in ev.violations)

    # Hard constraint breach (price < 80000) -> infeasible
    bad = evaluate_offer(
        issues,
        {"price": 75000, "payment_terms": "NET_30", "delivery_days": 20, "warranty_months": 24},
        batna_utility=0.35,
        max_discount_pct=15.0,
    )
    assert bad.is_feasible is False
    assert any(v.code == "HARD_MIN_VIOLATION" for v in bad.violations)
    assert any(v.code == "ORG_MAX_DISCOUNT_EXCEEDED" for v in bad.violations)


def test_honest_zopa_never_fabricates_unknown_counterparty_bounds():
    issues = _sample_multi_issue_specs()

    # Unknown counterparty bounds -> INSUFFICIENT_DATA
    live_zopa = compute_zopa(issues, counterparty_reservation_bounds=None)
    assert live_zopa.status == "INSUFFICIENT_DATA"
    assert live_zopa.zopa_exists is None

    # Single-issue known bounds with positive overlap
    single = [
        IssueSpec(
            issue_key="price",
            label="Price",
            issue_type=IssueType.NUMERIC,
            direction=IssueDirection.HIGHER_IS_BETTER,
            weight=1.0,
            utility_curve=UtilityCurve.LINEAR,
            target_value=100000,
            reservation_value=82000,
        )
    ]
    pos = compute_zopa(single, counterparty_reservation_bounds={"price": 94000}, source_basis="KNOWN_SIMULATION")
    assert pos.status == "CALCULATED"
    assert pos.zopa_exists is True
    assert pos.single_issue_range == {"min": 82000.0, "max": 94000.0, "width": 12000.0, "midpoint": 88000.0}

    neg = compute_zopa(single, counterparty_reservation_bounds={"price": 76000}, source_basis="KNOWN_SIMULATION")
    assert neg.status == "NO_ZOPA"
    assert neg.zopa_exists is False


def test_negotiation_fsm_transitions():
    assert validate_negotiation_transition(NegotiationState.CREATED, NegotiationState.INITIALIZED) == NegotiationState.INITIALIZED
    assert validate_negotiation_transition(NegotiationState.INITIALIZED, NegotiationState.NEGOTIATING) == NegotiationState.NEGOTIATING
    assert validate_negotiation_transition(NegotiationState.NEGOTIATING, NegotiationState.ACCEPTED) == NegotiationState.ACCEPTED

    # Terminal states cannot transition
    with pytest.raises(ValidationDomainError):
        validate_negotiation_transition(NegotiationState.ACCEPTED, NegotiationState.NEGOTIATING)
    with pytest.raises(ValidationDomainError):
        validate_negotiation_transition(NegotiationState.DEADLOCK, NegotiationState.ACCEPTED)


def test_strategy_generator_opponent_simulator_and_deterministic_evaluator():
    issues = _sample_multi_issue_specs()
    strategies = generate_candidate_strategies(
        issues,
        latest_counterparty_terms=None,
        batna_utility=0.35,
        rounds_completed=1,
        max_rounds=8,
        max_discount_pct=20.0,
        approval_discount_threshold_pct=10.0,
    )
    assert len(strategies) == 5
    assert any(s.strategy_type == "VALUE_CREATING" for s in strategies)

    # Hardliner opponent refuses extreme one-sided offer (all terms at our max target)
    opp_cfg = OpponentConfig(style="HARDLINER", difficulty="HARD", patience_rounds=3, acceptance_utility_threshold=0.70)
    dec1 = simulate_opponent_response(
        issues,
        incoming_terms={"price": 100000, "payment_terms": "ANNUAL_UPFRONT", "delivery_days": 14, "warranty_months": 12},
        config=opp_cfg,
        round_number=1,
    )
    assert dec1.action == NegotiationAction.COUNTEROFFER

    # After patience expires with extreme offer, opponent walks away
    dec_walk = simulate_opponent_response(
        issues,
        incoming_terms={"price": 100000, "payment_terms": "ANNUAL_UPFRONT", "delivery_days": 14, "warranty_months": 12},
        config=opp_cfg,
        round_number=3,
    )
    assert dec_walk.action == NegotiationAction.WALK_AWAY

    # Deterministic evaluator computes all 8 metrics cleanly
    now = datetime.now(timezone.utc)
    metrics = compute_deterministic_evaluation(
        state=NegotiationState.ACCEPTED,
        batna_utility=0.35,
        issues=issues,
        rounds=[
            {"actor": "OUR_TEAM", "utility_score": 0.90, "is_feasible": True, "terms_json": {"price": 98000}},
            {"actor": "OUR_TEAM", "utility_score": 0.72, "is_feasible": True, "terms_json": {"price": 92000}},
        ],
        created_at=now - timedelta(seconds=120),
        closed_at=now,
    )
    assert metrics["utility_achievement_pct"] == 72.0
    assert metrics["constraint_compliance_rate_pct"] == 100.0
    assert metrics["outcome_vs_target_pct"] == 92.0
    assert metrics["duration_seconds"] == 120
