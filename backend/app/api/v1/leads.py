from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.v1.deps import TenantContext, require_permission
from app.api.v1.schemas_m2 import (
    LeadCreateRequest,
    LeadResponse,
    LeadUpdateRequest,
    PaginatedLeadsResponse,
)
from app.application import lead_service
from app.core.rbac import Permission
from app.domain.leads.scoring import LeadStatus
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/leads", tags=["leads"])


def _to_lead_response(lead) -> LeadResponse:
    return LeadResponse(
        id=lead.id,
        organization_id=lead.organization_id,
        customer_id=lead.customer_id,
        customer_name=lead.customer.display_name if lead.customer else "Unknown",
        conversation_id=lead.conversation_id,
        source=lead.source,
        status=LeadStatus(lead.status),
        qualification_score=lead.qualification_score,
        score_breakdown=lead.score_breakdown_json or [],
        criteria=lead.criteria_json or {},
        assigned_user_id=lead.assigned_user_id,
        estimated_value=lead.estimated_value,
        currency=lead.currency,
        expected_close_date=lead.expected_close_date,
        tags=lead.tags_json or [],
        created_at=lead.created_at,
        updated_at=lead.updated_at,
    )


@router.get("", response_model=PaginatedLeadsResponse)
def list_leads(
    status_filter: LeadStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: TenantContext = Depends(require_permission(Permission.DEAL_READ)),
    db: Session = Depends(get_db),
) -> PaginatedLeadsResponse:
    items, total = lead_service.list_leads(
        db, organization_id=ctx.organization_id, status=status_filter, limit=limit, offset=offset
    )
    return PaginatedLeadsResponse(
        total=total, limit=limit, offset=offset, items=[_to_lead_response(x) for x in items]
    )


@router.post("", response_model=LeadResponse, status_code=status.HTTP_201_CREATED)
def create_lead(
    payload: LeadCreateRequest,
    ctx: TenantContext = Depends(require_permission(Permission.DEAL_WRITE)),
    db: Session = Depends(get_db),
) -> LeadResponse:
    lead = lead_service.create_lead(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        customer_id=payload.customer_id,
        conversation_id=payload.conversation_id,
        source=payload.source,
        estimated_value=payload.estimated_value,
        currency=payload.currency,
        expected_close_date=payload.expected_close_date,
        has_confirmed_budget=payload.has_confirmed_budget,
        is_decision_maker=payload.is_decision_maker,
        has_clear_need=payload.has_clear_need,
        timeline_days=payload.timeline_days,
        tags=payload.tags,
        ip_address=ctx.ip_address,
    )
    return _to_lead_response(lead)


@router.patch("/{lead_id}", response_model=LeadResponse)
def update_lead(
    lead_id: UUID,
    payload: LeadUpdateRequest,
    ctx: TenantContext = Depends(require_permission(Permission.DEAL_WRITE)),
    db: Session = Depends(get_db),
) -> LeadResponse:
    lead = lead_service.update_lead(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        lead_id=lead_id,
        status=payload.status,
        estimated_value=payload.estimated_value,
        expected_close_date=payload.expected_close_date,
        has_confirmed_budget=payload.has_confirmed_budget,
        is_decision_maker=payload.is_decision_maker,
        has_clear_need=payload.has_clear_need,
        timeline_days=payload.timeline_days,
        tags=payload.tags,
        ip_address=ctx.ip_address,
    )
    return _to_lead_response(lead)
