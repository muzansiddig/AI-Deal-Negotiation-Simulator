from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.application.audit_service import record_audit_event
from app.core.errors import ConflictError, NotFoundError
from app.domain.conversations.state_machine import ChannelProvider
from app.domain.customers.provenance import merge_customer_attributes
from app.infrastructure.db.models import Customer, CustomerIdentity


def list_customers(
    db: Session,
    *,
    organization_id: UUID,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Customer], int]:
    base = (
        select(Customer)
        .options(selectinload(Customer.identities))
        .where(Customer.organization_id == organization_id)
    )
    count_q = select(func.count(Customer.id)).where(Customer.organization_id == organization_id)

    if search and search.strip():
        pat = f"%{search.strip()}%"
        cond = or_(Customer.display_name.ilike(pat), Customer.email.ilike(pat), Customer.phone.ilike(pat))
        base = base.where(cond)
        count_q = count_q.where(cond)

    total = db.scalar(count_q) or 0
    items = list(db.scalars(base.order_by(Customer.updated_at.desc()).offset(offset).limit(limit)).all())
    return items, int(total)


def get_customer(db: Session, *, organization_id: UUID, customer_id: UUID) -> Customer:
    cust = db.scalar(
        select(Customer)
        .options(selectinload(Customer.identities))
        .where(Customer.id == customer_id, Customer.organization_id == organization_id)
    )
    if cust is None:
        raise NotFoundError("Customer not found.")
    return cust


def create_customer(
    db: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    display_name: str,
    email: str | None = None,
    phone: str | None = None,
    attributes: dict | None = None,
    preferences: dict | None = None,
    interests: list[str] | None = None,
    objections: list[str] | None = None,
    tags: list[str] | None = None,
    notes: str = "",
    ip_address: str | None = None,
) -> Customer:
    merged_attrs = merge_customer_attributes({}, attributes or {})
    customer = Customer(
        organization_id=organization_id,
        display_name=display_name.strip(),
        email=email.strip().lower() if email else None,
        phone=phone.strip() if phone else None,
        attributes_json=merged_attrs,
        preferences_json=preferences or {},
        interests_json=interests or [],
        objections_json=objections or [],
        tags_json=tags or [],
        notes=notes.strip(),
    )
    db.add(customer)
    db.flush()

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="customer.created",
        resource_type="customer",
        resource_id=str(customer.id),
        ip_address=ip_address,
        metadata={"display_name": customer.display_name},
    )
    db.flush()
    db.refresh(customer)
    loaded = get_customer(db, organization_id=organization_id, customer_id=customer.id)
    db.commit()
    return loaded


def update_customer(
    db: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    customer_id: UUID,
    display_name: str | None = None,
    email: str | None = None,
    phone: str | None = None,
    attributes: dict | None = None,
    allow_provenance_downgrade: bool = False,
    preferences: dict | None = None,
    interests: list[str] | None = None,
    objections: list[str] | None = None,
    tags: list[str] | None = None,
    notes: str | None = None,
    ip_address: str | None = None,
) -> Customer:
    cust = get_customer(db, organization_id=organization_id, customer_id=customer_id)
    if display_name is not None:
        cust.display_name = display_name.strip()
    if email is not None:
        cust.email = email.strip().lower() or None
    if phone is not None:
        cust.phone = phone.strip() or None
    if attributes is not None:
        cust.attributes_json = merge_customer_attributes(
            cust.attributes_json or {},
            attributes,
            allow_downgrade=allow_provenance_downgrade,
        )
    if preferences is not None:
        cust.preferences_json = preferences
    if interests is not None:
        cust.interests_json = interests
    if objections is not None:
        cust.objections_json = objections
    if tags is not None:
        cust.tags_json = tags
    if notes is not None:
        cust.notes = notes.strip()

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="customer.updated",
        resource_type="customer",
        resource_id=str(cust.id),
        ip_address=ip_address,
        metadata={"updated_attributes": list((attributes or {}).keys())},
    )
    db.flush()
    db.refresh(cust)
    loaded = get_customer(db, organization_id=organization_id, customer_id=cust.id)
    db.commit()
    return loaded


def link_customer_identity(
    db: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    customer_id: UUID,
    provider: ChannelProvider,
    external_sender_id: str,
    display_handle: str | None = None,
    ip_address: str | None = None,
) -> CustomerIdentity:
    get_customer(db, organization_id=organization_id, customer_id=customer_id)
    existing = db.scalar(
        select(CustomerIdentity).where(
            CustomerIdentity.organization_id == organization_id,
            CustomerIdentity.provider == provider.value,
            CustomerIdentity.external_sender_id == external_sender_id.strip(),
        )
    )
    if existing is not None:
        raise ConflictError("This social identity is already linked in this organization.")

    identity = CustomerIdentity(
        organization_id=organization_id,
        customer_id=customer_id,
        provider=provider.value,
        external_sender_id=external_sender_id.strip(),
        display_handle=display_handle.strip() if display_handle else None,
    )
    db.add(identity)
    db.flush()

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="customer.identity_linked",
        resource_type="customer_identity",
        resource_id=str(identity.id),
        ip_address=ip_address,
        metadata={"provider": provider.value, "customer_id": str(customer_id)},
    )
    db.flush()
    db.refresh(identity)
    db.commit()
    return identity
