from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from app.core.errors import ValidationDomainError


class AutonomyMode(StrEnum):
    COPILOT = "COPILOT"
    SUPERVISED_AUTONOMY = "SUPERVISED_AUTONOMY"
    CONTROLLED_AUTONOMY = "CONTROLLED_AUTONOMY"


class PlanTier(StrEnum):
    FREE_TRIAL = "FREE_TRIAL"
    STARTER = "STARTER"
    PROFESSIONAL = "PROFESSIONAL"
    BUSINESS = "BUSINESS"
    ENTERPRISE = "ENTERPRISE"


DEFAULT_PLAN_LIMITS: dict[PlanTier, dict[str, int]] = {
    PlanTier.FREE_TRIAL: {
        "max_channels": 1,
        "monthly_conversations": 250,
        "max_members": 3,
        "max_kb_documents": 10,
        "monthly_negotiations": 25,
    },
    PlanTier.STARTER: {
        "max_channels": 2,
        "monthly_conversations": 1500,
        "max_members": 10,
        "max_kb_documents": 50,
        "monthly_negotiations": 150,
    },
    PlanTier.PROFESSIONAL: {
        "max_channels": 5,
        "monthly_conversations": 10000,
        "max_members": 30,
        "max_kb_documents": 250,
        "monthly_negotiations": 1000,
    },
    PlanTier.BUSINESS: {
        "max_channels": 15,
        "monthly_conversations": 50000,
        "max_members": 100,
        "max_kb_documents": 1000,
        "monthly_negotiations": 5000,
    },
    PlanTier.ENTERPRISE: {
        "max_channels": 100,
        "monthly_conversations": 500000,
        "max_members": 1000,
        "max_kb_documents": 10000,
        "monthly_negotiations": 50000,
    },
}


@dataclass(frozen=True)
class PolicyInput:
    autonomy_mode: AutonomyMode
    max_discount_pct: Decimal
    min_margin_pct: Decimal
    require_human_approval_above_discount_pct: Decimal
    approved_tone: str
    restricted_commitments: list[str]


def validate_organization_policy(policy: PolicyInput) -> None:
    if not (Decimal("0") <= policy.max_discount_pct <= Decimal("100")):
        raise ValidationDomainError("max_discount_pct must be between 0 and 100.")
    if not (Decimal("0") <= policy.min_margin_pct <= Decimal("100")):
        raise ValidationDomainError("min_margin_pct must be between 0 and 100.")
    if not (Decimal("0") <= policy.require_human_approval_above_discount_pct <= Decimal("100")):
        raise ValidationDomainError("require_human_approval_above_discount_pct must be between 0 and 100.")
    if policy.require_human_approval_above_discount_pct > policy.max_discount_pct:
        raise ValidationDomainError(
            "Human approval discount threshold cannot exceed the organization's maximum discount limit."
        )
    if policy.autonomy_mode == AutonomyMode.CONTROLLED_AUTONOMY and policy.max_discount_pct > Decimal("30"):
        raise ValidationDomainError(
            "CONTROLLED_AUTONOMY cannot be combined with max_discount_pct above 30% without explicit executive override."
        )
