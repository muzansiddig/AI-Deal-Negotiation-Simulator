from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.v1.deps import TenantContext, require_permission
from app.api.v1.schemas_m3 import (
    DealCreateRequest,
    DealIssueResponse,
    DealResponse,
    NegotiationCreateRequest,
    NegotiationSessionSummaryResponse,
    PaginatedDealsResponse,
)
from app.application import deal_service, negotiation_service
from app.core.rbac import Permission
from app.domain.negotiation.models import (
    DealRole,
    IssueDirection,
    IssueType,
    NegotiationMode,
    NegotiationState,
    UtilityCurve,
)
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/deals", tags=["deals"])


def to_deal_response(deal) -> DealResponse:
    return DealResponse(
        id=deal.id,
        organization_id=deal.organization_id,
        customer_id=deal.customer_id,
        customer_name=deal.customer.display_name if deal.customer else "Unknown",
        lead_id=deal.lead_id,
        title=deal.title,
        deal_type=deal.deal_type,
        our_role=DealRole(deal.our_role),
        currency=deal.currency,
        status=deal.status,
        issues=[
            DealIssueResponse(
                id=i.id,
                issue_key=i.issue_key,
                label=i.label,
                issue_type=IssueType(i.issue_type),
                direction=IssueDirection(i.direction),
                weight=i.weight,
                utility_curve=UtilityCurve(i.utility_curve),
                target_value=i.target_value_json.get("value"),
                reservation_value=i.reservation_value_json.get("value"),
                hard_min=i.hard_min,
                hard_max=i.hard_max,
                curve_params=i.curve_params_json or {},
            )
            for i in (deal.issues or [])
        ],
        created_at=deal.created_at,
        updated_at=deal.updated_at,
    )


def to_session_summary(s) -> NegotiationSessionSummaryResponse:
    return NegotiationSessionSummaryResponse(
        id=s.id,
        organization_id=s.organization_id,
        deal_id=s.deal_id,
        mode=NegotiationMode(s.mode),
        state=NegotiationState(s.state),
        batna_utility=s.batna_utility,
        batna_description=s.batna_description or "",
        max_rounds=s.max_rounds,
        deadline_at=s.deadline_at,
        final_agreement=s.final_agreement_json,
        version=s.version,
        created_at=s.created_at,
        closed_at=s.closed_at,
    )


@router.get("", response_model=PaginatedDealsResponse)
def list_deals(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: TenantContext = Depends(require_permission(Permission.DEAL_READ)),
    db: Session = Depends(get_db),
) -> PaginatedDealsResponse:
    items, total = deal_service.list_deals(db, organization_id=ctx.organization_id, limit=limit, offset=offset)
    return PaginatedDealsResponse(
        total=total, limit=limit, offset=offset, items=[to_deal_response(d) for d in items]
    )


@router.post("", response_model=DealResponse, status_code=status.HTTP_201_CREATED)
def create_deal(
    payload: DealCreateRequest,
    ctx: TenantContext = Depends(require_permission(Permission.DEAL_WRITE)),
    db: Session = Depends(get_db),
) -> DealResponse:
    deal = deal_service.create_deal(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        customer_id=payload.customer_id,
        lead_id=payload.lead_id,
        title=payload.title,
        deal_type=payload.deal_type,
        our_role=payload.our_role,
        currency=payload.currency,
        issues_payload=[i.model_dump() for i in payload.issues],
        ip_address=ctx.ip_address,
    )
    return to_deal_response(deal)


@router.get("/{deal_id}", response_model=DealResponse)
def get_deal(
    deal_id: UUID,
    ctx: TenantContext = Depends(require_permission(Permission.DEAL_READ)),
    db: Session = Depends(get_db),
) -> DealResponse:
    return to_deal_response(deal_service.get_deal(db, organization_id=ctx.organization_id, deal_id=deal_id))


@router.get("/{deal_id}/negotiations", response_model=list[NegotiationSessionSummaryResponse])
def list_deal_negotiations(
    deal_id: UUID,
    ctx: TenantContext = Depends(require_permission(Permission.DEAL_READ)),
    db: Session = Depends(get_db),
) -> list[NegotiationSessionSummaryResponse]:
    sessions = negotiation_service.list_deal_negotiations(
        db, organization_id=ctx.organization_id, deal_id=deal_id
    )
    return [to_session_summary(s) for s in sessions]


@router.post("/{deal_id}/negotiations", response_model=NegotiationSessionSummaryResponse, status_code=status.HTTP_201_CREATED)
def start_negotiation(
    deal_id: UUID,
    payload: NegotiationCreateRequest,
    ctx: TenantContext = Depends(require_permission(Permission.NEGOTIATION_EXECUTE)),
    db: Session = Depends(get_db),
) -> NegotiationSessionSummaryResponse:
    session = negotiation_service.create_negotiation_session(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        deal_id=deal_id,
        mode=payload.mode,
        batna_utility=payload.batna_utility,
        batna_description=payload.batna_description,
        max_rounds=payload.max_rounds,
        deadline_at=payload.deadline_at,
        opponent_sim_config=payload.opponent_sim_config.model_dump() if payload.opponent_sim_config else None,
        ip_address=ctx.ip_address,
    )
    return to_session_summary(session)
