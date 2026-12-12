from dataclasses import dataclass
from decimal import Decimal

from app.domain.policies.models import AutonomyMode


@dataclass(frozen=True)
class AutonomyDecision:
    execute_automatically: bool
    requires_approval: bool
    escalate_to_human: bool
    risk_level: str  # LOW | MEDIUM | HIGH
    reason: str
    blocked_by_policy: bool = False


def evaluate_autonomy_decision(
    *,
    autonomy_mode: AutonomyMode | str,
    max_discount_pct: Decimal,
    approval_discount_threshold_pct: Decimal,
    restricted_commitments: list[str],
    proposed_discount_pct: Decimal,
    confidence: float,
    requires_escalation: bool,
    injection_detected: bool,
    proposed_reply: str,
) -> AutonomyDecision:
    """
    Backend-enforced AI Autonomy Gate.
    The AI can NEVER bypass organization policies, discount caps, or approval gates.
    """
    mode = AutonomyMode(autonomy_mode)

    # 1. Security override: prompt injection ALWAYS escalates as HIGH risk
    if injection_detected:
        return AutonomyDecision(
            execute_automatically=False,
            requires_approval=True,
            escalate_to_human=True,
            risk_level="HIGH",
            reason="Prompt injection attempt detected in untrusted input; escalated for human review.",
        )

    # 2. Hard policy cap: discount above organization max_discount_pct is NEVER auto-executed
    if proposed_discount_pct > max_discount_pct:
        return AutonomyDecision(
            execute_automatically=False,
            requires_approval=True,
            escalate_to_human=True,
            risk_level="HIGH",
            reason=(
                f"Proposed discount ({proposed_discount_pct}%) exceeds organization maximum "
                f"({max_discount_pct}%). Blocked from autonomous execution."
            ),
            blocked_by_policy=True,
        )

    # 3. Restricted commitments check (e.g., refund exceptions, custom SLA)
    reply_lower = (proposed_reply or "").lower()
    for restricted in restricted_commitments or []:
        token = restricted.replace("_", " ").replace("no ", "").strip().lower()
        if token and len(token) >= 4 and token in reply_lower:
            return AutonomyDecision(
                execute_automatically=False,
                requires_approval=True,
                escalate_to_human=True,
                risk_level="HIGH",
                reason=f"Proposed reply touches restricted commitment policy ('{restricted}').",
            )

    # 4. Model uncertainty / explicit escalation
    if requires_escalation or confidence < 0.70:
        return AutonomyDecision(
            execute_automatically=False,
            requires_approval=True,
            escalate_to_human=True,
            risk_level="MEDIUM",
            reason=f"Low confidence ({confidence:.2f}) or missing verified KB evidence; human review required.",
        )

    # 5. Autonomy mode enforcement
    if mode == AutonomyMode.COPILOT:
        return AutonomyDecision(
            execute_automatically=False,
            requires_approval=True,
            escalate_to_human=False,
            risk_level="LOW" if proposed_discount_pct == 0 else "MEDIUM",
            reason="COPILOT mode requires human approval before sending any AI-proposed response.",
        )

    if mode == AutonomyMode.SUPERVISED_AUTONOMY:
        if proposed_discount_pct > Decimal("0"):
            return AutonomyDecision(
                execute_automatically=False,
                requires_approval=True,
                escalate_to_human=False,
                risk_level="MEDIUM",
                reason="SUPERVISED_AUTONOMY requires human approval for all commercial discount offers.",
            )
        if confidence < 0.75:
            return AutonomyDecision(
                execute_automatically=False,
                requires_approval=True,
                escalate_to_human=False,
                risk_level="MEDIUM",
                reason=f"Confidence ({confidence:.2f}) below SUPERVISED_AUTONOMY threshold (0.75).",
            )
        return AutonomyDecision(
            execute_automatically=True,
            requires_approval=False,
            escalate_to_human=False,
            risk_level="LOW",
            reason="Approved low-risk grounded response under SUPERVISED_AUTONOMY.",
        )

    # CONTROLLED_AUTONOMY: permitted strictly up to approval_discount_threshold_pct
    if proposed_discount_pct > approval_discount_threshold_pct:
        return AutonomyDecision(
            execute_automatically=False,
            requires_approval=True,
            escalate_to_human=False,
            risk_level="MEDIUM",
            reason=(
                f"Proposed discount ({proposed_discount_pct}%) exceeds auto-approval threshold "
                f"({approval_discount_threshold_pct}%) under CONTROLLED_AUTONOMY."
            ),
        )

    return AutonomyDecision(
        execute_automatically=True,
        requires_approval=False,
        escalate_to_human=False,
        risk_level="LOW",
        reason="Authorized within organization CONTROLLED_AUTONOMY guardrails.",
    )
