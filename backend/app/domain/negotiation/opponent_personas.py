"""SIMULATION-only LLM-persona opponents (EASY / MEDIUM / HARD) and post-session scorecard.

Hard invariants:
- Strictly restricted to `NegotiationMode.SIMULATION`. Invoking on a `LIVE` session raises
  `ValidationDomainError` immediately to guarantee LIVE vs SIMULATION segregation.
- Deterministic `simulate_opponent_response` ALWAYS decides the action (ACCEPT / COUNTEROFFER /
  WALK_AWAY) and the exact numerical terms. Persona/LLM phrasing is strictly post-validated
  via `validate_draft_numbers_against_candidate()` so no hallucinated numbers appear.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.core.errors import ValidationDomainError
from app.domain.negotiation.models import (
    IssueSpec,
    NegotiationAction,
    NegotiationMode,
    OpponentConfig,
    OpponentDecision,
)
from app.domain.negotiation.opponent import simulate_opponent_response


@dataclass(frozen=True)
class OpponentPersonaProfile:
    difficulty: str  # "EASY" | "MEDIUM" | "HARD"
    persona_name: str
    default_style: str
    acceptance_utility_threshold: float
    patience_rounds: int
    tone_en: str
    tone_ar: str


PERSONA_PROFILES: dict[str, OpponentPersonaProfile] = {
    "EASY": OpponentPersonaProfile(
        difficulty="EASY",
        persona_name="Collaborative Regional Supplier",
        default_style="COLLABORATIVE",
        acceptance_utility_threshold=0.52,
        patience_rounds=8,
        tone_en="Warm, relationship-focused, willing to concede early to secure long-term volume.",
        tone_ar="ودود ويركز على الشراكة طويلة الأمد ومستعد لتقديم تنازلات مبكرة لتثبيت الطلب.",
    ),
    "MEDIUM": OpponentPersonaProfile(
        difficulty="MEDIUM",
        persona_name="Balanced Commercial Account Director",
        default_style="COMPETITIVE",
        acceptance_utility_threshold=0.62,
        patience_rounds=6,
        tone_en="Professional, analytical, trades concessions conditionally across price, payment, and warranty.",
        tone_ar="مهني وتحليلي، يبادل التنازلات بشكل مشروط بين السعر وشروط الدفع والضمان.",
    ),
    "HARD": OpponentPersonaProfile(
        difficulty="HARD",
        persona_name="Hardliner Sole-Source Distributor",
        default_style="HARDLINER",
        acceptance_utility_threshold=0.72,
        patience_rounds=4,
        tone_en="Firm, margin-protective, slow to concede, ready to walk away if utility stays below threshold.",
        tone_ar="حازم ويحمي هامش الربح، بطيء في التنازل ومستعد للانسحاب إذا بقي العرض دون الحد.",
    ),
}


def get_persona_profile(difficulty: str | None) -> OpponentPersonaProfile:
    key = str(difficulty or "MEDIUM").strip().upper()
    return PERSONA_PROFILES.get(key, PERSONA_PROFILES["MEDIUM"])


def _format_terms_summary(terms: dict[str, Any]) -> str:
    return ", ".join(f"{k}={v}" for k, v in terms.items())


def _deterministic_persona_dialogue(
    *,
    profile: OpponentPersonaProfile,
    decision: OpponentDecision,
    round_number: int,
    language: str = "en",
) -> str:
    summary = _format_terms_summary(decision.terms)
    if language == "ar":
        if decision.action == NegotiationAction.ACCEPT:
            return f"[{profile.persona_name} — {profile.difficulty}] نقبل حزمة الشروط المقترحة في الجولة {round_number}: {summary}."
        if decision.action == NegotiationAction.WALK_AWAY:
            return f"[{profile.persona_name} — {profile.difficulty}] نعتذر، لا يمكننا الاستمرار بعد الجولة {round_number} لأن العرض دون حد الجدوى لدينا."
        return f"[{profile.persona_name} — {profile.difficulty}] بعد مراجعة الجولة {round_number} نقترح العرض المضاد التالي: {summary}."

    if decision.action == NegotiationAction.ACCEPT:
        return (
            f"[{profile.persona_name} ({profile.difficulty})] We accept your round {round_number} "
            f"proposal: {summary}."
        )
    if decision.action == NegotiationAction.WALK_AWAY:
        return (
            f"[{profile.persona_name} ({profile.difficulty})] We must walk away after round {round_number}; "
            f"the package remains below our commercial floor."
        )
    return (
        f"[{profile.persona_name} ({profile.difficulty})] Counteroffer for round {round_number}: {summary}."
    )


def simulate_persona_opponent_turn(
    *,
    session_mode: str | NegotiationMode,
    our_issues: list[IssueSpec],
    incoming_terms: dict[str, Any],
    config: OpponentConfig,
    round_number: int,
    language: str = "en",
    llm_provider: Any | None = None,
) -> OpponentDecision:
    """Run deterministic opponent engine + optional post-validated LLM persona dialogue (SIMULATION ONLY)."""
    mode_val = session_mode.value if isinstance(session_mode, NegotiationMode) else str(session_mode).upper()
    if mode_val != NegotiationMode.SIMULATION.value:
        raise ValidationDomainError(
            "SIMULATION_ONLY_FEATURE: Simulated LLM-persona opponents are strictly prohibited in LIVE sessions."
        )

    profile = get_persona_profile(config.difficulty)
    enriched_cfg = OpponentConfig(
        style=config.style or profile.default_style,
        difficulty=profile.difficulty,
        acceptance_utility_threshold=config.acceptance_utility_threshold or profile.acceptance_utility_threshold,
        patience_rounds=config.patience_rounds or profile.patience_rounds,
        weights_override=config.weights_override,
        target_overrides=config.target_overrides,
        reservation_overrides=config.reservation_overrides,
    )

    decision = simulate_opponent_response(
        our_issues,
        incoming_terms=incoming_terms,
        config=enriched_cfg,
        round_number=round_number,
    )

    dialogue = _deterministic_persona_dialogue(
        profile=profile,
        decision=decision,
        round_number=round_number,
        language=language,
    )

    if llm_provider is not None and decision.action == NegotiationAction.COUNTEROFFER:
        try:
            from decimal import Decimal
            from app.infrastructure.ai.provider import validate_draft_numbers_against_candidate

            gen = llm_provider.draft_reply(
                customer_messages=[
                    f"Simulated opponent ({profile.persona_name}, {profile.difficulty}): "
                    f"{profile.tone_ar if language == 'ar' else profile.tone_en}"
                ],
                kb_chunks=[],
                approved_tone="PROFESSIONAL",
                max_discount_pct=Decimal("0"),
                approved_candidate={"proposed_terms": decision.terms},
            )
            candidate_text = gen.output.proposed_reply.strip()
            valid, _ = validate_draft_numbers_against_candidate(
                candidate_text,
                approved_candidate={"proposed_terms": decision.terms},
            )
            if valid and candidate_text:
                dialogue = f"[{profile.persona_name} ({profile.difficulty})] {candidate_text}"
        except Exception:
            pass

    return OpponentDecision(
        action=decision.action,
        terms=decision.terms,
        opponent_utility=decision.opponent_utility,
        message=dialogue,
    )


def build_simulation_scorecard(
    *,
    session_mode: str | NegotiationMode,
    session_state: str,
    difficulty: str,
    batna_utility: float,
    max_rounds: int,
    our_role: str,
    rounds: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build an explainable post-session training scorecard for SIMULATION sessions ONLY."""
    mode_val = session_mode.value if isinstance(session_mode, NegotiationMode) else str(session_mode).upper()
    if mode_val != NegotiationMode.SIMULATION.value:
        raise ValidationDomainError(
            "SIMULATION_ONLY_FEATURE: Simulation scorecards are strictly restricted to SIMULATION sessions."
        )

    profile = get_persona_profile(difficulty)
    total_rounds = len(rounds)
    feasible_rounds = sum(1 for r in rounds if r.get("is_feasible", True))
    compliance_rate = round(feasible_rounds / total_rounds, 4) if total_rounds > 0 else 1.0

    scored = [float(r["utility_score"]) for r in rounds if r.get("utility_score") is not None]
    final_utility = round(scored[-1], 4) if scored else None
    surplus = round(final_utility - batna_utility, 4) if final_utility is not None else None

    priced: list[float] = []
    for r in rounds:
        t = r.get("terms_json") or r.get("terms") or {}
        for key in ("unit_price", "price", "total_price"):
            if key in t and t[key] is not None and not isinstance(t[key], bool):
                try:
                    val = float(t[key])
                    if val > 0:
                        priced.append(val)
                        break
                except (TypeError, ValueError):
                    pass

    savings_pct: float | None = None
    if len(priced) >= 2 and priced[0] > 0:
        opening, closing = priced[0], priced[-1]
        pct = ((opening - closing) / opening * 100.0) if our_role == "BUYER" else ((closing - opening) / opening * 100.0)
        savings_pct = round(pct, 2)

    score = 0.0
    if session_state == "ACCEPTED" and final_utility is not None:
        score += min(60.0, final_utility * 60.0)
        score += 20.0 if (surplus or 0.0) > 0 else 0.0
        score += compliance_rate * 20.0
    elif session_state in ("REJECTED", "DEADLOCK"):
        score += 35.0 if (final_utility is None or final_utility < batna_utility) else 15.0
        score += compliance_rate * 20.0
    else:
        score += (final_utility or 0.0) * 40.0 + compliance_rate * 20.0

    grade = (
        "A" if score >= 85 else
        "B" if score >= 70 else
        "C" if score >= 55 else
        "D" if score >= 40 else
        "F"
    )

    coaching: list[str] = []
    if compliance_rate < 1.0:
        coaching.append("Avoid submitting offers that violate configured hard bounds or discount policies.")
    if surplus is not None and surplus <= 0:
        coaching.append("Final utility did not exceed BATNA; consider walking away earlier or trading secondary issues.")
    if session_state == "ACCEPTED" and (surplus or 0.0) > 0.15:
        coaching.append("Strong agreement achieved well above BATNA while respecting all policy constraints.")
    if total_rounds >= max_rounds and session_state != "ACCEPTED":
        coaching.append("Session reached round limit; try opening with package trade-offs earlier to avoid deadlock.")
    if not coaching:
        coaching.append("Solid policy-compliant simulation performance; test against HARD difficulty next.")

    return {
        "mode": "SIMULATION",
        "difficulty": profile.difficulty,
        "persona_name": profile.persona_name,
        "final_state": session_state,
        "grade": grade,
        "numeric_score": round(score, 1),
        "our_final_utility": final_utility,
        "batna_utility": round(batna_utility, 4),
        "surplus_over_batna": surplus,
        "savings_pct_vs_opening": savings_pct,
        "constraint_compliance_rate": compliance_rate,
        "rounds_used": total_rounds,
        "max_rounds": max_rounds,
        "coaching_feedback": coaching,
    }
