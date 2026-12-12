from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, Field


class CustomerIntent(StrEnum):
    PRICING_INQUIRY = "PRICING_INQUIRY"
    DISCOUNT_REQUEST = "DISCOUNT_REQUEST"
    OBJECTION = "OBJECTION"
    CONTRACT_TERMS = "CONTRACT_TERMS"
    REFUND_OR_COMPLAINT = "REFUND_OR_COMPLAINT"
    GENERAL_INQUIRY = "GENERAL_INQUIRY"


class AiReplySuggestionOutput(BaseModel):
    intent: CustomerIntent
    sentiment: str = Field(pattern="^(POSITIVE|NEUTRAL|NEGATIVE)$")
    detected_objections: list[str] = Field(default_factory=list)
    language: str = Field(default="en", max_length=16)
    confidence: float = Field(ge=0.0, le=1.0)
    requires_escalation: bool = False
    escalation_reason: str | None = None
    grounded_chunk_ids: list[str] = Field(default_factory=list)
    proposed_discount_pct: Decimal = Field(default=Decimal("0.00"), ge=0, le=100)
    proposed_reply: str = Field(min_length=5, max_length=4000)
    post_validation_passed: bool = True
    unapproved_numbers_detected: list[str] = Field(default_factory=list)
