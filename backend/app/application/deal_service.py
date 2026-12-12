from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.application.audit_service import record_audit_event
from app.core.errors import NotFoundError
from app.domain.negotiation.models import (
    DealRole,
    IssueDirection,
    IssueSpec,
    IssueType,
    UtilityCurve,
)
from app.domain.negotiation.utility import validate_issue_weights
from app.infrastructure.db.models import Customer, Deal, DealIssue, Lead


def issue_row_to_spec(row: DealIssue) -> IssueSpec:
    return IssueSpec(
        issue_key=row.issue_key,
        label=row.label,
        issue_type=IssueType(row.issue_type),
        direction=IssueDirection(row.direction),
        weight=float(row.weight),
        utility_curve=UtilityCurve(row.utility_curve),
        target_value=row.target_value_json.get("value"),
        reservation_value=row.reservation_value_json.get("value"),
        hard_min=float(row.hard_min) if row.hard_min is not None else None,
        hard_max=float(row.hard_max) if row.hard_max is not None else None,
        curve_params=row.curve_params_json or {},
    )


def list_deals(
    db: Session,
    *,
    organization_id: UUID,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Deal], int]:
    base = (
        select(Deal)
        .options(selectinload(Deal.customer), selectinload(Deal.issues))
        .where(Deal.organization_id == organization_id)
    )
    total = db.scalar(select(func.count(Deal.id)).where(Deal.organization_id == organization_id)) or 0
    items = list(db.scalars(base.order_by(Deal.updated_at.desc()).offset(offset).limit(limit)).all())
    return items, int(total)


def get_deal(db: Session, *, organization_id: UUID, deal_id: UUID) -> Deal:
    deal = db.scalar(
        select(Deal)
        .options(selectinload(Deal.customer), selectinload(Deal.issues))
        .where(Deal.id == deal_id, Deal.organization_id == organization_id)
    )
    if deal is None:
        raise NotFoundError("Deal not found.")
    return deal


def create_deal(
    db: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    customer_id: UUID,
    lead_id: UUID | None,
    title: str,
    deal_type: str,
    our_role: DealRole,
    currency: str,
    issues_payload: list[dict],
    ip_address: str | None = None,
) -> Deal:
    customer = db.scalar(
        select(Customer.id).where(Customer.id == customer_id, Customer.organization_id == organization_id)
    )
    if customer is None:
        raise NotFoundError("Customer not found in this organization.")

    if lead_id is not None:
        lead = db.scalar(select(Lead.id).where(Lead.id == lead_id, Lead.organization_id == organization_id))
        if lead is None:
            raise NotFoundError("Lead not found in this organization.")

    # Validate domain issue specs and weights sum == 1.0 BEFORE inserting anything
    domain_specs = [
        IssueSpec(
            issue_key=i["issue_key"].strip(),
            label=i["label"].strip(),
            issue_type=IssueType(i["issue_type"]),
            direction=IssueDirection(i["direction"]),
            weight=float(i["weight"]),
            utility_curve=UtilityCurve(i["utility_curve"]),
            target_value=i["target_value"],
            reservation_value=i["reservation_value"],
            hard_min=float(i["hard_min"]) if i.get("hard_min") is not None else None,
            hard_max=float(i["hard_max"]) if i.get("hard_max") is not None else None,
            curve_params=i.get("curve_params") or {},
        )
        for i in issues_payload
    ]
    validate_issue_weights(domain_specs)

    deal = Deal(
        organization_id=organization_id,
        customer_id=customer_id,
        lead_id=lead_id,
        title=title.strip(),
        deal_type=deal_type.strip() or "COMMERCIAL_CONTRACT",
        our_role=our_role.value,
        currency=currency.strip().upper(),
        status="ACTIVE",
        created_by_user_id=actor_user_id,
    )
    db.add(deal)
    db.flush()

    for spec in domain_specs:
        db.add(
            DealIssue(
                organization_id=organization_id,
                deal_id=deal.id,
                issue_key=spec.issue_key,
                label=spec.label,
                issue_type=spec.issue_type.value,
                direction=spec.direction.value,
                weight=Decimal(str(round(spec.weight, 4))),
                utility_curve=spec.utility_curve.value,
                target_value_json={"value": spec.target_value},
                reservation_value_json={"value": spec.reservation_value},
                hard_min=Decimal(str(spec.hard_min)) if spec.hard_min is not None else None,
                hard_max=Decimal(str(spec.hard_max)) if spec.hard_max is not None else None,
                curve_params_json=spec.curve_params,
            )
        )

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="deal.created",
        resource_type="deal",
        resource_id=str(deal.id),
        ip_address=ip_address,
        metadata={"title": deal.title, "issues_count": len(domain_specs)},
    )
    db.flush()
    loaded = get_deal(db, organization_id=organization_id, deal_id=deal.id)
    db.commit()
    return loaded
