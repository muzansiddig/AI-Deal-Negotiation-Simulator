from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.application.audit_service import record_audit_event
from app.core.errors import NotFoundError
from app.domain.leads.scoring import (
    LeadQualificationCriteria,
    LeadStatus,
    calculate_lead_qualification_score,
)
from app.infrastructure.db.models import Conversation, Customer, CustomerIdentity, Lead


def _count_verified_channels(db: Session, *, organization_id: UUID, customer: Customer) -> int:
    count = 0
    if customer.email:
        count += 1
    if customer.phone:
        count += 1
    ident_count = db.scalar(
        select(func.count(CustomerIdentity.id)).where(
            CustomerIdentity.organization_id == organization_id,
            CustomerIdentity.customer_id == customer.id,
        )
    )
    return count + int(ident_count or 0)


def list_leads(
    db: Session,
    *,
    organization_id: UUID,
    status: LeadStatus | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Lead], int]:
    base = (
        select(Lead)
        .options(selectinload(Lead.customer))
        .where(Lead.organization_id == organization_id)
    )
    count_q = select(func.count(Lead.id)).where(Lead.organization_id == organization_id)
    if status is not None:
        base = base.where(Lead.status == status.value)
        count_q = count_q.where(Lead.status == status.value)

    total = db.scalar(count_q) or 0
    items = list(db.scalars(base.order_by(Lead.updated_at.desc()).offset(offset).limit(limit)).all())
    return items, int(total)


def create_lead(
    db: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    customer_id: UUID,
    conversation_id: UUID | None = None,
    source: str = "INBOX",
    estimated_value: Decimal = Decimal("0"),
    currency: str = "USD",
    expected_close_date: date | None = None,
    has_confirmed_budget: bool = False,
    is_decision_maker: bool = False,
    has_clear_need: bool = False,
    timeline_days: int | None = None,
    tags: list[str] | None = None,
    ip_address: str | None = None,
) -> Lead:
    customer = db.scalar(
        select(Customer).where(Customer.id == customer_id, Customer.organization_id == organization_id)
    )
    if customer is None:
        raise NotFoundError("Customer not found in this organization.")

    if conversation_id is not None:
        conv = db.scalar(
            select(Conversation.id).where(
                Conversation.id == conversation_id, Conversation.organization_id == organization_id
            )
        )
        if conv is None:
            raise NotFoundError("Conversation not found in this organization.")

    verified_channels = _count_verified_channels(db, organization_id=organization_id, customer=customer)
    criteria = LeadQualificationCriteria(
        has_confirmed_budget=has_confirmed_budget,
        is_decision_maker=is_decision_maker,
        has_clear_need=has_clear_need,
        timeline_days=timeline_days,
        estimated_value=estimated_value,
        verified_contact_channels=verified_channels,
    )
    scoring = calculate_lead_qualification_score(criteria)

    lead = Lead(
        organization_id=organization_id,
        customer_id=customer_id,
        conversation_id=conversation_id,
        source=source.strip() or "INBOX",
        status=scoring["recommended_status"],
        qualification_score=scoring["score"],
        score_breakdown_json=scoring["breakdown"],
        criteria_json={
            "has_confirmed_budget": has_confirmed_budget,
            "is_decision_maker": is_decision_maker,
            "has_clear_need": has_clear_need,
            "timeline_days": timeline_days,
            "verified_contact_channels": verified_channels,
        },
        assigned_user_id=actor_user_id,
        estimated_value=estimated_value,
        currency=currency.strip().upper(),
        expected_close_date=expected_close_date,
        tags_json=tags or [],
    )
    db.add(lead)
    db.flush()

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="lead.created",
        resource_type="lead",
        resource_id=str(lead.id),
        ip_address=ip_address,
        metadata={"score": lead.qualification_score, "status": lead.status},
    )
    db.flush()
    loaded = db.scalar(select(Lead).options(selectinload(Lead.customer)).where(Lead.id == lead.id))
    db.commit()
    return loaded


def update_lead(
    db: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    lead_id: UUID,
    status: LeadStatus | None = None,
    estimated_value: Decimal | None = None,
    expected_close_date: date | None = None,
    has_confirmed_budget: bool | None = None,
    is_decision_maker: bool | None = None,
    has_clear_need: bool | None = None,
    timeline_days: int | None = None,
    tags: list[str] | None = None,
    ip_address: str | None = None,
) -> Lead:
    lead = db.scalar(
        select(Lead)
        .options(selectinload(Lead.customer))
        .where(Lead.id == lead_id, Lead.organization_id == organization_id)
    )
    if lead is None:
        raise NotFoundError("Lead not found.")

    if estimated_value is not None:
        lead.estimated_value = estimated_value
    if expected_close_date is not None:
        lead.expected_close_date = expected_close_date
    if tags is not None:
        lead.tags_json = tags

    prev_criteria = dict(lead.criteria_json or {})
    b = prev_criteria.get("has_confirmed_budget", False) if has_confirmed_budget is None else has_confirmed_budget
    dm = prev_criteria.get("is_decision_maker", False) if is_decision_maker is None else is_decision_maker
    need = prev_criteria.get("has_clear_need", False) if has_clear_need is None else has_clear_need
    tl = prev_criteria.get("timeline_days") if timeline_days is None else timeline_days
    verified_channels = _count_verified_channels(db, organization_id=organization_id, customer=lead.customer)

    scoring = calculate_lead_qualification_score(
        LeadQualificationCriteria(
            has_confirmed_budget=bool(b),
            is_decision_maker=bool(dm),
            has_clear_need=bool(need),
            timeline_days=tl,
            estimated_value=lead.estimated_value,
            verified_contact_channels=verified_channels,
        )
    )
    lead.qualification_score = scoring["score"]
    lead.score_breakdown_json = scoring["breakdown"]
    lead.criteria_json = {
        "has_confirmed_budget": bool(b),
        "is_decision_maker": bool(dm),
        "has_clear_need": bool(need),
        "timeline_days": tl,
        "verified_contact_channels": verified_channels,
    }
    if status is not None:
        lead.status = status.value

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="lead.updated",
        resource_type="lead",
        resource_id=str(lead.id),
        ip_address=ip_address,
        metadata={"score": lead.qualification_score, "status": lead.status},
    )
    db.flush()
    db.refresh(lead)
    db.commit()
    return lead
