"""Phase 3: Deterministic seeded property-based invariant tests (zero native DLL dependency).

Seeded with SEED=20261212 so every generated case is 100% reproducible across Windows,
Linux, and CI environments without platform-specific binary wheels.
"""

from decimal import Decimal
import random

import pytest

from app.core.errors import ValidationDomainError
from app.domain.negotiation.financial import align_currency_amount, calculate_commercial_totals
from app.domain.negotiation.models import IssueDirection, IssueSpec, IssueType, NegotiationState, UtilityCurve
from app.domain.negotiation.state_machine import TERMINAL_STATES, validate_negotiation_transition
from app.domain.negotiation.utility import evaluate_offer
from app.domain.negotiation.zopa import compute_zopa
from app.domain.policies.approval_integrity import compute_payload_sha256

SEED = 20261212
CURRENCIES = ["USD", "EUR", "GBP", "SAR", "AED", "CAD", "CHF"]


def _rand_dec(rng: random.Random, lo_cents: int, hi_cents: int) -> Decimal:
    return (Decimal(rng.randint(lo_cents, hi_cents)) / Decimal("100")).quantize(Decimal("0.01"))


def test_property_offer_exceeding_hard_max_is_never_feasible_150_cases():
    rng = random.Random(SEED + 1)
    for _ in range(150):
        hard_max = _rand_dec(rng, 1000, 5_000_000)
        excess = _rand_dec(rng, 1, 1_000_000)
        target = (hard_max * Decimal("0.80")).quantize(Decimal("0.01"))
        issue = IssueSpec(
            issue_key="price",
            label="Unit Price",
            issue_type=IssueType.NUMERIC,
            direction=IssueDirection.LOWER_IS_BETTER,
            weight=1.0,
            utility_curve=UtilityCurve.LINEAR,
            target_value=target,
            reservation_value=hard_max,
            hard_min=Decimal("0.01"),
            hard_max=hard_max,
        )
        res = evaluate_offer([issue], {"price": hard_max + excess}, batna_utility=0.0, deal_currency="USD")
        assert res.is_feasible is False
        assert any(v.code == "HARD_MAX_VIOLATION" for v in res.violations)


def test_property_offer_hard_min_boundary_and_below_150_cases():
    rng = random.Random(SEED + 2)
    for _ in range(150):
        hard_min = _rand_dec(rng, 1000, 5_000_000)
        shortfall = _rand_dec(rng, 1, 999)
        target = (hard_min * Decimal("1.25")).quantize(Decimal("0.01"))
        issue = IssueSpec(
            issue_key="price",
            label="Unit Price",
            issue_type=IssueType.NUMERIC,
            direction=IssueDirection.HIGHER_IS_BETTER,
            weight=1.0,
            utility_curve=UtilityCurve.LINEAR,
            target_value=target,
            reservation_value=hard_min,
            hard_min=hard_min,
        )
        # Exact hard_min is feasible (kills M07_weaken_hard_min_bound mutant)
        exact = evaluate_offer([issue], {"price": hard_min}, batna_utility=0.0, deal_currency="USD")
        assert exact.is_feasible is True

        # Strictly below hard_min is ALWAYS infeasible
        below = evaluate_offer([issue], {"price": hard_min - shortfall}, batna_utility=0.0, deal_currency="USD")
        assert below.is_feasible is False
        assert any(v.code == "HARD_MIN_VIOLATION" for v in below.violations)


def test_property_commercial_totals_decimal_identities_and_zero_guards_150_cases():
    rng = random.Random(SEED + 3)

    # Zero unit_price and zero quantity are ALWAYS rejected (kills M02 & M03 mutants)
    with pytest.raises(ValidationDomainError, match="unit_price"):
        calculate_commercial_totals(unit_price="0.00", quantity="10", currency="USD")
    with pytest.raises(ValidationDomainError, match="quantity"):
        calculate_commercial_totals(unit_price="10.00", quantity="0", currency="USD")

    for _ in range(150):
        unit_price = _rand_dec(rng, 1, 10_000_000)
        quantity = rng.randint(1, 10000)
        discount_pct = _rand_dec(rng, 0, 5000)
        tax_pct = _rand_dec(rng, 0, 2500)
        currency = rng.choice(CURRENCIES)

        calc = calculate_commercial_totals(
            unit_price=unit_price,
            quantity=quantity,
            currency=currency,
            discount_pct=discount_pct,
            tax_pct=tax_pct,
        )
        assert calc.net_subtotal == calc.gross_subtotal - calc.discount_amount
        assert calc.grand_total == calc.net_subtotal + calc.tax_amount
        assert calc.net_subtotal >= Decimal("0.00")
        assert calc.grand_total >= calc.net_subtotal


def test_property_currency_mismatch_never_passes_without_rate_100_cases():
    rng = random.Random(SEED + 4)
    for _ in range(100):
        c1 = rng.choice(CURRENCIES)
        c2 = rng.choice(CURRENCIES)
        amount = _rand_dec(rng, 100, 1_000_000)
        if c1 == c2:
            res = align_currency_amount(amount, source_currency=c1, target_currency=c2)
            assert res.converted is False
            assert res.converted_amount == amount
        else:
            with pytest.raises(ValidationDomainError, match="Currency mismatch"):
                align_currency_amount(amount, source_currency=c1, target_currency=c2)


def test_property_single_issue_zopa_overlap_invariant_150_cases():
    rng = random.Random(SEED + 5)
    # Exact equality boundary: buyer_max == supplier_min -> ZOPA exists with width 0.0 (kills M12 mutant)
    eq_issue = IssueSpec(
        issue_key="price",
        label="Unit Price",
        issue_type=IssueType.NUMERIC,
        direction=IssueDirection.LOWER_IS_BETTER,
        weight=1.0,
        utility_curve=UtilityCurve.LINEAR,
        target_value=Decimal("80.00"),
        reservation_value=Decimal("100.00"),
    )
    z_eq = compute_zopa(
        [eq_issue],
        counterparty_reservation_bounds={"price": Decimal("100.00")},
        source_basis="KNOWN_SIMULATION",
    )
    assert z_eq.status == "CALCULATED"
    assert z_eq.zopa_exists is True
    assert z_eq.single_issue_range == {"min": 100.0, "max": 100.0, "width": 0.0, "midpoint": 100.0}

    for _ in range(150):
        buyer_max = _rand_dec(rng, 1000, 100_000)
        supplier_min = _rand_dec(rng, 1000, 100_000)
        issue = IssueSpec(
            issue_key="price",
            label="Unit Price",
            issue_type=IssueType.NUMERIC,
            direction=IssueDirection.LOWER_IS_BETTER,
            weight=1.0,
            utility_curve=UtilityCurve.LINEAR,
            target_value=(buyer_max * Decimal("0.8")).quantize(Decimal("0.01")),
            reservation_value=buyer_max,
        )
        z = compute_zopa(
            [issue],
            counterparty_reservation_bounds={"price": supplier_min},
            source_basis="KNOWN_SIMULATION",
        )
        if buyer_max >= supplier_min:
            assert z.status == "CALCULATED"
            assert z.zopa_exists is True
            assert z.single_issue_range is not None
            assert z.single_issue_range["min"] == float(supplier_min)
            assert z.single_issue_range["max"] == float(buyer_max)
            assert z.single_issue_range["width"] == float((buyer_max - supplier_min).quantize(Decimal("0.01")))
        else:
            assert z.status == "NO_ZOPA"
            assert z.zopa_exists is False
            assert z.single_issue_range is None


def test_property_terminal_states_are_strictly_immutable_all_pairs():
    for terminal in TERMINAL_STATES:
        for target in NegotiationState:
            with pytest.raises(ValidationDomainError):
                validate_negotiation_transition(terminal, target)


def test_property_approval_sha256_canonical_and_tamper_evident_100_cases():
    rng = random.Random(SEED + 6)
    for idx in range(100):
        text = f"proposal-{idx}-{rng.randint(1, 999999)}"
        disc = rng.randint(0, 50)
        h1 = compute_payload_sha256({"reply": text, "discount": disc})
        h2 = compute_payload_sha256({"discount": disc, "reply": text})
        h_tampered = compute_payload_sha256({"reply": text + "!", "discount": disc})
        assert h1 == h2
        assert h1 != h_tampered
