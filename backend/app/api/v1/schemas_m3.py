from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.domain.negotiation.models import (
    DealRole,
    IssueDirection,
    IssueType,
    NegotiationActor,
    NegotiationMode,
    NegotiationState,
    UtilityCurve,
)


class DealIssueCreateSchema(BaseModel):
    issue_key: str = Field(min_length=1, max_length=64)
    label: str = Field(min_length=1, max_length=160)
    issue_type: IssueType = IssueType.NUMERIC
    direction: IssueDirection = IssueDirection.HIGHER_IS_BETTER
    weight: Decimal = Field(gt=0, le=1)
    utility_curve: UtilityCurve = UtilityCurve.LINEAR
    target_value: Any
    reservation_value: Any
    hard_min: Decimal | None = None
    hard_max: Decimal | None = None
    curve_params: dict[str, Any] = Field(default_factory=dict)


class DealIssueResponse(BaseModel):
    id: UUID
    issue_key: str
    label: str
    issue_type: IssueType
    direction: IssueDirection
    weight: Decimal
    utility_curve: UtilityCurve
    target_value: Any
    reservation_value: Any
    hard_min: Decimal | None
    hard_max: Decimal | None
    curve_params: dict[str, Any]


class DealCreateRequest(BaseModel):
    customer_id: UUID
    lead_id: UUID | None = None
    title: str = Field(min_length=2, max_length=250)
    deal_type: str = Field(default="COMMERCIAL_CONTRACT", max_length=64)
    our_role: DealRole = DealRole.SELLER
    currency: str = Field(default="USD", min_length=3, max_length=8)
    issues: list[DealIssueCreateSchema] = Field(min_length=1)

    @field_validator("title")
    @classmethod
    def _non_blank_title(cls, v: str) -> str:
        stripped = v.strip()
        if len(stripped) < 2:
            raise ValueError("Deal title must contain at least 2 non-whitespace characters.")
        return stripped


class DealResponse(BaseModel):
    id: UUID
    organization_id: UUID
    customer_id: UUID
    customer_name: str
    lead_id: UUID | None
    title: str
    deal_type: str
    our_role: DealRole
    currency: str
    status: str
    issues: list[DealIssueResponse]
    created_at: datetime
    updated_at: datetime


class PaginatedDealsResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[DealResponse]


class OpponentSimConfigSchema(BaseModel):
    style: str = Field(default="COMPETITIVE", pattern="^(COMPETITIVE|COLLABORATIVE|HARDLINER)$")
    difficulty: str = Field(default="MEDIUM", pattern="^(EASY|MEDIUM|HARD)$")
    patience_rounds: int = Field(default=6, ge=2, le=20)
    acceptance_utility_threshold: float = Field(default=0.65, ge=0.2, le=0.98)
    reservation_overrides: dict[str, Any] = Field(default_factory=dict)
    target_overrides: dict[str, Any] = Field(default_factory=dict)
    weights_override: dict[str, float] = Field(default_factory=dict)


class NegotiationCreateRequest(BaseModel):
    mode: NegotiationMode = NegotiationMode.LIVE
    batna_utility: Decimal = Field(default=Decimal("0.3000"), ge=0, le=1)
    batna_description: str = Field(default="", max_length=1000)
    max_rounds: int = Field(default=10, ge=1, le=50)
    deadline_at: datetime | None = None
    opponent_sim_config: OpponentSimConfigSchema | None = None


class NegotiationSessionSummaryResponse(BaseModel):
    id: UUID
    organization_id: UUID
    deal_id: UUID
    mode: NegotiationMode
    state: NegotiationState
    batna_utility: Decimal
    batna_description: str
    max_rounds: int
    deadline_at: datetime | None
    final_agreement: dict[str, Any] | None
    version: int
    created_at: datetime
    closed_at: datetime | None


class NegotiationRoundResponse(BaseModel):
    id: UUID
    session_id: UUID
    round_number: int
    actor: str
    action_type: str
    terms: dict[str, Any]
    utility_score: Decimal | None
    utility_breakdown: list[dict[str, Any]]
    constraint_violations: list[dict[str, Any]]
    is_feasible: bool
    message_text: str
    created_at: datetime


class NegotiationEvaluationResponse(BaseModel):
    id: UUID
    session_id: UUID
    deterministic_metrics: dict[str, Any]
    ai_semantic_eval: dict[str, Any] | None
    created_at: datetime


class SubmitOfferRequest(BaseModel):
    actor: NegotiationActor = NegotiationActor.OUR_TEAM
    terms: dict[str, Any]
    message_text: str = Field(default="", max_length=4000)
    expected_version: int = Field(ge=1)


class AcceptNegotiationRequest(BaseModel):
    expected_version: int = Field(ge=1)
    note: str = Field(default="", max_length=1000)


class RejectNegotiationRequest(BaseModel):
    expected_version: int = Field(ge=1)
    reason: str = Field(default="", max_length=1000)
    cancel: bool = False
