from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class DealRole(StrEnum):
    SELLER = "SELLER"
    BUYER = "BUYER"


class DealStatus(StrEnum):
    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    WON = "WON"
    LOST = "LOST"
    CANCELLED = "CANCELLED"


class NegotiationMode(StrEnum):
    LIVE = "LIVE"
    SIMULATION = "SIMULATION"


class NegotiationState(StrEnum):
    CREATED = "CREATED"
    INITIALIZED = "INITIALIZED"
    NEGOTIATING = "NEGOTIATING"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    DEADLOCK = "DEADLOCK"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


class NegotiationActor(StrEnum):
    OUR_TEAM = "OUR_TEAM"
    COUNTERPARTY = "COUNTERPARTY"
    SIM_OPPONENT = "SIM_OPPONENT"


class NegotiationAction(StrEnum):
    OFFER = "OFFER"
    COUNTEROFFER = "COUNTEROFFER"
    ACCEPT = "ACCEPT"
    REJECT = "REJECT"
    REQUEST_INFORMATION = "REQUEST_INFORMATION"
    WALK_AWAY = "WALK_AWAY"


class IssueType(StrEnum):
    NUMERIC = "NUMERIC"
    CATEGORICAL = "CATEGORICAL"


class IssueDirection(StrEnum):
    HIGHER_IS_BETTER = "HIGHER_IS_BETTER"
    LOWER_IS_BETTER = "LOWER_IS_BETTER"


class UtilityCurve(StrEnum):
    LINEAR = "LINEAR"
    PIECEWISE_LINEAR = "PIECEWISE_LINEAR"
    THRESHOLD = "THRESHOLD"
    NONLINEAR = "NONLINEAR"
    CATEGORICAL = "CATEGORICAL"


@dataclass(frozen=True)
class IssueSpec:
    issue_key: str
    label: str
    issue_type: IssueType
    direction: IssueDirection
    weight: float
    utility_curve: UtilityCurve
    target_value: Any
    reservation_value: Any
    hard_min: float | None = None
    hard_max: float | None = None
    curve_params: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class IssueUtilityDetail:
    issue_key: str
    label: str
    offered_value: Any
    weight: float
    raw_utility: float
    weighted_utility: float
    curve: str
    explanation: str


@dataclass(frozen=True)
class ConstraintViolation:
    code: str
    issue_key: str | None
    severity: str  # HARD | POLICY_APPROVAL
    message: str


@dataclass(frozen=True)
class OfferEvaluation:
    is_feasible: bool
    meets_batna: bool
    total_utility: float
    batna_utility: float
    utility_surplus_over_batna: float
    requires_human_approval: bool
    breakdown: list[IssueUtilityDetail]
    violations: list[ConstraintViolation]


@dataclass(frozen=True)
class ZopaResult:
    status: str  # CALCULATED | NO_ZOPA | INSUFFICIENT_DATA
    mode: str  # SINGLE_ISSUE | MULTI_ISSUE | UNKNOWN
    zopa_exists: bool | None
    source_basis: str  # KNOWN_SIMULATION | USER_ESTIMATED | UNAVAILABLE
    single_issue_range: dict[str, float] | None
    explanation: str


@dataclass(frozen=True)
class StrategyCandidate:
    strategy_type: str
    label: str
    proposed_terms: dict[str, Any]
    our_utility: float
    concession_cost: float
    constraint_safe: bool
    requires_human_approval: bool
    rationale: str
    uncertainty_note: str


@dataclass(frozen=True)
class OpponentConfig:
    style: str = "COMPETITIVE"  # COMPETITIVE | COLLABORATIVE | HARDLINER
    difficulty: str = "MEDIUM"  # EASY | MEDIUM | HARD
    patience_rounds: int = 6
    acceptance_utility_threshold: float = 0.65
    reservation_overrides: dict[str, Any] = field(default_factory=dict)
    target_overrides: dict[str, Any] = field(default_factory=dict)
    weights_override: dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class OpponentDecision:
    action: NegotiationAction
    terms: dict[str, Any]
    opponent_utility: float
    message: str
